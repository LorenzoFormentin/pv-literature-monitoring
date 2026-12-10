"""T32 (ADR 0032): equal-weight field similarity of a case duplicate pair.

Information for the operator only: detection, evidence, weighted score and decisions do not change.
No network: FakeEmbeddings or scripted vectors. Every value is invented.
"""

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest
from fakes import FakeEmbeddings
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agent import case_dedup
from agent.case_dedup import CaseSnapshot, new_pair_similarities, persist
from agent.case_similarity import field_similarities
from agent.indexing import process_next
from agent.providers import CallInfo, EmbeddingResult, LLMError, Outcome
from app.models import (
    AuditEvent,
    Case,
    CaseDuplicateCandidate,
    CaseDuplicateEvidence,
    CaseField,
    CaseSchema,
    DuplicateDecision,
    Product,
)
from tests import test_case_dedup, test_duplicate_review
from tests.test_postgres import new_case

# The same fixtures as T22 and T23: committing sessions, Qdrant, a synthetic policy, the API.
concurrent_sessions = test_case_dedup.concurrent_sessions
qdrant = test_case_dedup.qdrant
policy = test_case_dedup.policy
review = test_duplicate_review.review
KEYS = ["patient_age", "patient_sex", "reported_term", "dose"]
SECRET = "Synthetic Secret Value"


class Scripted:
    """Vectors given by text; counts the calls; fails when asked to."""

    def __init__(self, vectors: dict[str, list[float]] | None = None, fail: bool = False) -> None:
        self.vectors = vectors or {}
        self.fail = fail
        self.calls: list[list[str]] = []

    def embed(self, texts: list[str]) -> EmbeddingResult:
        self.calls.append(texts)
        if self.fail:
            raise LLMError(Outcome.UNAVAILABLE, "fake failure", CallInfo())
        return EmbeddingResult(vectors=[self.vectors[t] for t in texts], attempts=1)


def test_one_cosine_per_field_then_the_simple_mean() -> None:
    left = {"patient_age": "40 years", "patient_sex": "male", "reported_term": "rash"}
    right = {"patient_age": "41  years", "patient_sex": " male ", "dose": "5 mg"}
    service = Scripted({"40 years": [1.0, 0.0], "41 years": [0.6, 0.8]})

    result = field_similarities({7: (left, right)}, KEYS, service)

    # age 0.6, sex identical after spaces = 1 without a call; event and dose empty on one side.
    assert result == {7: (pytest.approx(0.8), 2, 4)}
    assert service.calls == [["40 years", "41 years"]]


def test_identical_values_need_no_call_and_lists_are_one_text() -> None:
    left = {"active_substance": ["beta", "alpha"], "reported_term": "rash"}
    right = {"active_substance": ["alpha", " beta"], "reported_term": "rash"}
    service = Scripted(fail=True)  # any call would fail the computation

    result = field_similarities({1: (left, right)}, ["active_substance", "reported_term"], service)

    assert result == {1: (1.0, 2, 2)} and service.calls == []


def test_negative_cosines_count_zero() -> None:
    service = Scripted({"a": [1.0, 0.0], "b": [-1.0, 0.0]})
    assert field_similarities({1: ({"dose": "a"}, {"dose": "b"})}, KEYS, service) == {
        1: (0.0, 1, 4)
    }


def test_a_service_error_is_not_computed_never_zero(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    pairs = {
        1: ({"reported_term": SECRET}, {"reported_term": "other"}),
        2: ({"patient_sex": "male"}, {"patient_sex": "male"}),  # identical: no call needed
        3: ({"patient_sex": "male"}, {"dose": "5 mg"}),  # nothing in common
    }
    result = field_similarities(pairs, KEYS, Scripted(fail=True))

    assert result == {1: (None, None, 4), 2: (1.0, 1, 4), 3: (None, 0, 4)}
    assert SECRET not in caplog.text


@pytest.mark.parametrize(
    "vectors",
    [{"x": [1.0, 0.0]}, {"x": [0.0, 0.0], "y": [1.0, 0.0]}, {"x": [1.0], "y": [1.0, 0.0]}],
)
def test_unusable_vectors_are_not_computed(vectors: dict) -> None:
    class Short(Scripted):
        def embed(self, texts):  # noqa: ANN001, ANN202
            return EmbeddingResult(vectors=[vectors[t] for t in texts if t in vectors])

    pairs = {1: ({"dose": "x"}, {"dose": "y"})}
    assert field_similarities(pairs, KEYS, Short()) == {1: (None, None, 4)}


# --- On PostgreSQL ---


@pytest.fixture
def sessions(engines):
    with engines[1].connect() as connection, connection.begin() as transaction:

        @contextmanager
        def factory():
            with Session(
                bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
            ) as db:
                yield db

        yield factory
        transaction.rollback()


def with_fields(db, **values) -> Case:
    case = new_case(db)
    ids = dict(db.execute(select(CaseSchema.field_key, CaseSchema.id)).all())
    for key, value in values.items():
        operator = None
        if isinstance(value, tuple):  # (AI value, operator correction)
            value, operator = value
        db.add(
            CaseField(case_id=case.id, field_id=ids[key], ai_value=value, operator_value=operator)
        )
    db.flush()
    return case


def snapshot(case: Case) -> CaseSnapshot:
    return CaseSnapshot(
        case.id, case.article_id, case.status, None, {"revision": f"r{case.id}"}, "indexed"
    )


DETAILS = {"score": 0.9, "input_fingerprints": ["a", "b"], "parameters": {}}


def test_new_pairs_use_the_effective_values_and_existing_pairs_are_skipped(sessions) -> None:
    with sessions() as db:
        origin = with_fields(db, reported_term="rash", patient_sex=("male", "female"))
        same = with_fields(db, reported_term="rash", patient_sex="female")
        known = with_fields(db, reported_term="rash")
        low, high = sorted((origin.id, known.id))
        db.add(CaseDuplicateCandidate(case_low_id=low, case_high_id=high, origin_case_id=origin.id))
        db.commit()
        ids = origin.id, same.id, known.id
    service = Scripted(fail=True)

    result = new_pair_similarities(sessions, ids[0], [ids[1], ids[2]], service)

    # The operator's correction (female) is the effective value: both fields are identical.
    assert result == {ids[1]: (1.0, 2, 16)}
    assert service.calls == []
    assert new_pair_similarities(sessions, ids[0], [ids[1]], None) == {}


def test_the_value_is_written_with_the_pair_and_changes_nothing_else(sessions) -> None:
    with sessions() as db:
        a, b, c = (with_fields(db, reported_term="rash") for _ in range(3))
        persist(db, snapshot(a), snapshot(b), None, dict(DETAILS), "p", "v", (0.75, 3, 16))
        persist(db, snapshot(a), snapshot(c), None, dict(DETAILS), "p", "v")
        # The same pair found again with new evidence keeps its first value.
        again = DETAILS | {"input_fingerprints": ["c", "d"]}
        persist(db, snapshot(a), snapshot(b), None, again, "p", "v", (0.1, 1, 16))
        rows = {
            (row.case_low_id, row.case_high_id): row
            for row in db.scalars(select(CaseDuplicateCandidate))
            if row.case_low_id in (a.id, b.id, c.id)
        }
        first = rows[tuple(sorted((a.id, b.id)))]
        assert (first.field_similarity, first.fields_compared, first.fields_total) == (0.75, 3, 16)
        second = rows[tuple(sorted((a.id, c.id)))]
        assert (second.field_similarity, second.fields_compared, second.fields_total) == (
            None,
            None,
            None,
        )
        evidence = db.scalars(
            select(CaseDuplicateEvidence.details).where(
                CaseDuplicateEvidence.candidate_id == first.id
            )
        ).all()
        assert len(evidence) == 2 and all(
            details["score"] == 0.9 and "field_similarity" not in str(details)
            for details in evidence
        )
        detected = db.scalars(
            select(AuditEvent.new_value).where(
                AuditEvent.action == "case.duplicate_detected", AuditEvent.case_id == a.id
            )
        ).all()
        assert detected and all("field_similarity" not in str(value) for value in detected)
        assert not db.scalar(select(func.count()).select_from(DuplicateDecision))
        assert {db.get(Case, x.id).status for x in (a, b, c)} == {"to_be_reviewed"}


def test_two_concurrent_creations_keep_one_value(concurrent_sessions) -> None:
    with concurrent_sessions() as db:
        a = with_fields(db, reported_term="rash")
        b = with_fields(db, reported_term="rash")
        a.status = b.status = "to_be_reviewed"
        db.commit()
        first, second = snapshot(a), snapshot(b)

    def create(value, wait=None):  # noqa: ANN001, ANN202
        with concurrent_sessions() as db:
            persist(db, first, second, None, dict(DETAILS), "p", "v", value)
            if wait is not None:
                wait()
            db.commit()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with concurrent_sessions() as db:
            persist(db, first, second, None, dict(DETAILS), "p", "v", (0.9, 4, 16))
            later = pool.submit(create, (0.2, 2, 16))  # blocks on the unique pair
            time.sleep(0.5)
            assert not later.done()
            db.commit()
        later.result(timeout=10)

    with concurrent_sessions() as db:
        rows = db.scalars(select(CaseDuplicateCandidate)).all()
        assert [(r.field_similarity, r.fields_compared) for r in rows] == [(0.9, 4)]


def test_the_list_shows_the_value_for_cases_only(review) -> None:
    db, client = review
    older, incoming, other, plain = test_duplicate_review.cases(
        db, "approved", "to_be_reviewed", "to_be_reviewed", "to_be_reviewed"
    )
    computed = test_duplicate_review.pair(db, incoming, older)
    computed.field_similarity, computed.fields_compared, computed.fields_total = 0.874, 9, 16
    failed = test_duplicate_review.pair(db, other, older)
    failed.fields_total = 16
    legacy = test_duplicate_review.pair(db, plain, older)
    db.flush()

    items = {
        item["id"]: item
        for item in client.get("/duplicates", params={"level": "case"}).json()["items"]
    }

    def cell(item_id):  # noqa: ANN001, ANN202
        item = items[item_id]
        return (
            item["case_field_similarity"],
            item["case_fields_compared"],
            item["case_fields_total"],
        )

    assert cell(computed.id) == (0.874, 9, 16)
    assert cell(failed.id) == (None, None, 16)
    assert cell(legacy.id) == (None, None, None)


def test_a_real_comparison_stores_the_value_and_keeps_the_score(sessions, qdrant, policy) -> None:
    """Through T20 indexing and T22 detection on Qdrant: the same evidence with or without T32."""
    with sessions() as db:
        a = test_case_dedup.setup_case(db, "synthetic alpha")
        b = test_case_dedup.setup_case(db, "synthetic alpha", article=a.article_id)
        db.add(Product(active_ingredient="synthetic alpha"))
        db.commit()
        ids = a.id, b.id
    for _ in ids:
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    service = Scripted({"24 years": [1.0, 0.0]})  # every compared value is identical: no call
    for _ in ids:
        assert case_dedup.process_comparison(sessions, qdrant, policy, None, service)

    with sessions() as db:
        candidate = db.scalars(
            select(CaseDuplicateCandidate).where(CaseDuplicateCandidate.case_low_id.in_(ids))
        ).one()
        assert (candidate.field_similarity, candidate.fields_compared) == (1.0, 3)
        assert candidate.fields_total == 16 and service.calls == []
        evidence = db.scalars(
            select(CaseDuplicateEvidence).where(CaseDuplicateEvidence.candidate_id == candidate.id)
        ).one()
        assert evidence.details["score"] >= policy.threshold
        assert not {"field_similarity", "fields_compared"} & set(evidence.details)
