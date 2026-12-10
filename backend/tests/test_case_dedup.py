import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fakes import FakeEmbeddings, FakeLLM
from fastapi import HTTPException
from sqlalchemy import func, insert, select, text
from sqlalchemy.orm import Session
from test_postgres import new_case

from agent import case_dedup
from agent.case_dedup import process_comparison, requeue_comparison
from agent.case_duplicate_explanation import process_explanation, requeue_explanation
from agent.case_similarity import RULES, Catalog, Policy, compare, load_policy
from agent.indexing import MAX_ATTEMPTS, process_next, requeue_record
from agent.providers import Outcome
from app.clinical_edits import DraftEdit, save_draft
from app.indexing_jobs import enqueue_case_comparison, enqueue_indexing
from app.models import (
    AuditEvent,
    Case,
    CaseDedupJob,
    CaseDuplicateCandidate,
    CaseDuplicateEvidence,
    CaseDuplicateExplanation,
    CaseField,
    CaseSchema,
    IndexingJob,
    Product,
    SearchRun,
)
from app.qdrant_client import QdrantClient, QdrantError


@pytest.fixture
def policy():
    return Policy(
        version="synthetic",
        active=True,
        retrieval="primary",
        rules=RULES,
        weights={"active_substance": 1, "reported_term": 4, "patient_age": 1, "semantic": 1},
        threshold=0.7,
        minimum_count=2,
        minimum_coverage=0.5,
        age_tolerance_days=2,
    )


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


@pytest.fixture
def qdrant():
    if not (url := os.getenv("TEST_QDRANT_URL")):
        pytest.skip("Set TEST_QDRANT_URL for real case comparisons")
    return QdrantClient(url, 8)


def setup_case(
    db,
    label,
    *,
    event="synthetic event",
    article=None,
    status="to_be_reviewed",
    run=None,
    edited=None,
    queue_index=True,
):
    case = new_case(db)
    if article is not None:
        case.article_id = article
    case.status = status
    fields = dict(db.execute(select(CaseSchema.field_key, CaseSchema.id)).all())
    db.add_all(
        [
            CaseField(case_id=case.id, field_id=fields["active_substance"], ai_value=label),
            CaseField(
                case_id=case.id,
                field_id=fields["reported_term"],
                ai_value=event,
                operator_value=edited,
            ),
            CaseField(case_id=case.id, field_id=fields["patient_age"], ai_value="24 years"),
        ]
    )
    if queue_index:
        enqueue_indexing(db, case_id=case.id, search_run_id=run)
        enqueue_case_comparison(db, case.id, run)
    return case


@pytest.fixture
def concurrent_sessions(engines, monkeypatch):
    """A fresh database with independently committing worker and operator sessions."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    owner = engines[0]
    database = f"t24_b1_{uuid4().hex}"
    with owner.connect().execution_options(isolation_level="AUTOCOMMIT") as admin:
        admin.execute(text(f"CREATE DATABASE {database}"))
        engine = create_engine(owner.url.set(database=database))
        try:
            with monkeypatch.context() as environment:
                environment.setenv("DB_NAME", database)
                environment.setenv("DB_USER", owner.url.username)
                environment.setenv("DB_PASSWORD", owner.url.password)
                command.upgrade(Config("alembic.ini"), "head")
            yield sessionmaker(bind=engine, expire_on_commit=False)
        finally:
            engine.dispose()
            admin.execute(text(f"DROP DATABASE {database}"))


def clinical_change(sessions, case_id, version, field, value, **extra):
    with sessions() as db:
        draft = save_draft(
            db,
            case_id,
            "user",
            uuid4().hex,
            DraftEdit(
                expected_version=version, fields={field: {"state": "set", "value": value, **extra}}
            ),
        )
        db.commit()
        return draft.version


def assert_waiting_on_postgres(sessions, pid):
    with sessions() as db:
        deadline = monotonic() + 8
        while not db.scalar(select(func.pg_blocking_pids(pid))):
            assert monotonic() < deadline, "Expected the competing transaction to wait"
            sleep(0.01)


@pytest.mark.parametrize("stage", ["embedding", "before_upsert", "after_upsert"])
def test_t24_edit_supersedes_running_t20(concurrent_sessions, qdrant, stage):
    sessions = concurrent_sessions
    entered, release = Event(), Event()
    with sessions() as db:
        case_id = setup_case(db, "alpha").id
        db.commit()

    def pause(at):
        if stage == at:
            entered.set()
            assert release.wait(15)

    class PausedEmbedding(FakeEmbeddings):
        def embed(self, texts):
            pause("embedding")
            return super().embed(texts)

    class PausedQdrant(QdrantClient):
        def upsert(self, *args, **kwargs):
            pause("before_upsert")
            response = super().upsert(*args, **kwargs)
            pause("after_upsert")
            return response

    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(
            process_next,
            sessions,
            PausedEmbedding(),
            PausedQdrant(qdrant.url, qdrant.dimensions),
            "fixture-space",
        )
        try:
            assert entered.wait(10)
            assert clinical_change(sessions, case_id, 0, "reported_term", "revised event") == 1
            assert clinical_change(sessions, case_id, 1, "active_substance", ["alpha", "beta"]) == 2
        finally:
            release.set()
        assert old.result(timeout=15)
    with sessions() as db:
        job = db.scalar(select(IndexingJob).where(IndexingJob.case_id == case_id))
        assert job.completed_at is None and job.vector_profile is None and job.attempts == 0
        assert db.get(CaseDedupJob, case_id).input_revision == "sheet-2"
        assert db.get(CaseDedupJob, case_id).revision is None
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    with sessions() as db:
        job = db.scalar(select(IndexingJob).where(IndexingJob.case_id == case_id))
        assert job.attempts == 1 and job.completed_at is not None
        assert job.vector_profile["preprocessing"] == "case-document-v2"
        comparison = db.get(CaseDedupJob, case_id)
        assert comparison.input_revision == "sheet-2"
        assert comparison.revision == job.vector_profile["revision"]
    with qdrant.reader("cases") as reader:
        assert reader.vector(case_id, comparison.revision)


def test_t24_late_qdrant_write_requires_targeted_repair(
    concurrent_sessions, qdrant, policy, tmp_path
):
    from app.clinical_decisions import Approval, approve_case
    from app.config import Settings
    from app.duplicate_decisions import DecisionRequest, decide
    from app.duplicate_detail import view
    from app.models import ClinicalDecision, DuplicateDecision

    sessions = concurrent_sessions
    entered, release = Event(), Event()
    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        approved = setup_case(db, "alpha")
        approved.synthetic_fixture = True
        origin, peer = approved.id, setup_case(db, "alpha").id
        db.flush()
        settings = Settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32)
        approval = Approval(expected_version=0, justification="Synthetic approval", attested=True)
        key = uuid4().hex
        with pytest.raises(HTTPException) as disclosure, db.begin_nested():
            approve_case(db, origin, "user", key, approval, settings)
        confirmed = approval.model_copy(
            update={"coverage_token": disclosure.value.detail["coverage_token"]}
        )
        approve_case(db, origin, "user", key, confirmed, settings)
        db.commit()
    for _ in range(2):
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        candidate = db.scalars(select(CaseDuplicateCandidate)).one()
        original_evidence = db.scalars(select(CaseDuplicateEvidence.id)).one()
        decide(
            db,
            "case",
            candidate.id,
            "user",
            uuid4().hex,
            DecisionRequest(
                outcome="dismissed",
                justification="Synthetic adjudication",
                review_version=view(db, "case", candidate).review_version,
            ),
        )
        requeue_comparison(db, origin)
        requeue_record(db, "cases", peer, tmp_path)
        db.commit()

    class LateWriter(QdrantClient):
        def upsert(self, *args, **kwargs):
            entered.set()
            assert release.wait(15)
            return super().upsert(*args, **kwargs)

    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(
            process_next,
            sessions,
            FakeEmbeddings(),
            LateWriter(qdrant.url, qdrant.dimensions),
            "fixture-space",
        )
        try:
            assert entered.wait(10)
            clinical_change(sessions, peer, 0, "patient_age", "25 years")
            assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
            with sessions() as db:
                latest = db.get(CaseDedupJob, peer).revision
        finally:
            release.set()
        assert old.result(timeout=15)
    with sessions() as db:
        assert db.get(CaseDedupJob, peer).revision == latest
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        result = db.get(CaseDedupJob, origin)
        assert result.outcome != "completed"
        assert result.coverage["diagnostics"]["point_revision_mismatch"] >= 1
        assert db.scalars(select(CaseDuplicateEvidence.id)).all() == [original_evidence]
        requeue_record(db, "cases", peer, tmp_path)
        db.commit()
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        repaired = db.get(CaseDedupJob, peer)
        assert repaired.revision != latest and repaired.outcome == "completed"
        assert repaired.input_revision == "sheet-1"
        assert len(db.scalars(select(CaseDuplicateEvidence.id)).all()) == 2
        assert db.get(CaseDuplicateEvidence, original_evidence) is not None
        assert db.get(Case, origin).status == "approved"
        assert db.get(ClinicalDecision, origin).outcome == "approved"
        assert db.scalar(select(func.count()).select_from(DuplicateDecision)) == 1


def test_t24_t22_peer_rejected_after_scoring_is_obsolete(
    concurrent_sessions, qdrant, policy, monkeypatch
):
    from app.clinical_decisions import Rejection, reject_case

    sessions = concurrent_sessions
    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        origin, peer = [setup_case(db, "alpha").id for _ in range(2)]
        db.commit()
    for _ in range(2):
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    entered, release = Event(), Event()
    compare_cases = case_dedup.compare_cases

    def pause_after_scoring(*args, **kwargs):
        result = compare_cases(*args, **kwargs)
        entered.set()
        assert release.wait(15)
        return result

    monkeypatch.setattr(case_dedup, "compare_cases", pause_after_scoring)
    with ThreadPoolExecutor(max_workers=1) as pool:
        worker = pool.submit(process_comparison, sessions, qdrant, policy)
        try:
            assert entered.wait(10)
            with sessions() as db:
                reject_case(
                    db,
                    peer,
                    "user",
                    uuid4().hex,
                    Rejection(expected_version=0, reason="Synthetic exclusion from population"),
                )
                db.commit()
        finally:
            release.set()
        assert worker.result(timeout=15)
    with sessions() as db:
        evidence = db.scalars(select(CaseDuplicateEvidence)).one()
        assert evidence.details["case_statuses"][str(peer)] == "to_be_reviewed"
        assert db.get(Case, peer).status == "excluded_rejected"
        job = db.get(CaseDedupJob, origin)
        assert job.outcome == "partial"
        assert job.coverage["diagnostics"]["peer_input_obsolete"] == 1


@pytest.mark.parametrize("target", ["origin", "peer"])
@pytest.mark.parametrize("change", ["structured", "provenance", "vector"])
def test_t24_edit_during_t22_comparison(
    concurrent_sessions, qdrant, policy, monkeypatch, target, change
):
    sessions = concurrent_sessions
    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        origin, peer = [setup_case(db, "alpha").id for _ in range(2)]
        onset = db.scalar(select(CaseSchema.id).where(CaseSchema.field_key == "event_onset"))
        for case_id in (origin, peer):
            db.add(
                CaseField(
                    case_id=case_id,
                    field_id=onset,
                    ai_value="2024-02-29",
                    passage=[{"block_index": 1, "locations": []}],
                )
            )
        db.commit()
    for _ in range(2):
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    target_id = origin if target == "origin" else peer
    with sessions() as db:
        previous = db.scalar(
            select(IndexingJob.vector_profile).where(IndexingJob.case_id == target_id)
        )
        db.get(CaseDedupJob, target_id).coverage = {"continuation": {"snapshot": "obsolete"}}
        db.commit()

    p = policy.model_copy(
        update={
            "weights": {**policy.weights, "event_onset": 1},
            "onset_tolerance_days": 3,
        }
    )
    entered, release = Event(), Event()
    real_compare = case_dedup.compare_cases

    def pause_after_scoring(*args, **kwargs):
        result = real_compare(*args, **kwargs)
        entered.set()
        assert release.wait(15)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(case_dedup, "compare_cases", pause_after_scoring)
        with ThreadPoolExecutor(max_workers=1) as pool:
            worker = pool.submit(process_comparison, sessions, qdrant, p)
            try:
                assert entered.wait(10)
                with sessions() as db:
                    assert db.get(CaseDedupJob, origin).lease
                field, value = {
                    "structured": ("event_onset", "2024-03-01"),
                    "provenance": ("event_onset", "2024-02-29"),
                    "vector": ("patient_age", "25 years"),
                }[change]
                source = {"passage_blocks": [1]} if change == "provenance" else {}
                assert clinical_change(sessions, target_id, 0, field, value, **source) == 1
                with sessions() as db:
                    edited = db.get(CaseDedupJob, target_id)
                    assert edited.input_revision == "sheet-1"
                    assert edited.completed_at is None and edited.coverage is None
                    assert edited.lease is None
                    index = db.scalar(select(IndexingJob).where(IndexingJob.case_id == target_id))
                    if change == "vector":
                        assert index.vector_profile is None and index.completed_at is None
                    else:
                        assert index.vector_profile == previous and index.completed_at is not None
            finally:
                release.set()
            assert worker.result(timeout=15)
    with sessions() as db:
        old_count = db.scalar(select(func.count()).select_from(CaseDuplicateEvidence))
        origin_job = db.get(CaseDedupJob, origin)
        if target == "origin":
            assert origin_job.completed_at is None and origin_job.coverage is None
            assert old_count == 0
        else:
            assert old_count == 1
            assert origin_job.outcome == "partial"
            assert origin_job.coverage["diagnostics"]["peer_input_obsolete"] == 1
            assert "continuation" not in origin_job.coverage
    if change == "vector":
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    for _ in range(2):
        process_comparison(sessions, qdrant, p)
    with sessions() as db:
        edited = db.get(CaseDedupJob, target_id)
        assert edited.completed_at is not None and edited.outcome == "completed"
        assert edited.coverage["origin_input_revision"] == "sheet-1"
        if target == "peer":
            fingerprints = db.scalars(select(CaseDuplicateEvidence.fingerprint)).all()
            assert len(set(fingerprints)) >= 2


def test_t24_draft_rollback_restores_index_and_comparison(sessions, qdrant, monkeypatch):
    from app import clinical_edits
    from app.models import CaseRevision

    with sessions() as db:
        case_id = setup_case(db, "alpha").id
        db.commit()
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    with sessions() as db:
        profile = db.scalar(
            select(IndexingJob.vector_profile).where(IndexingJob.case_id == case_id)
        )

    def fail_audit(*args, **kwargs):
        raise RuntimeError("Synthetic audit failure after job scheduling")

    monkeypatch.setattr(clinical_edits, "record_event", fail_audit)
    with pytest.raises(RuntimeError, match="audit failure"):
        clinical_change(sessions, case_id, 0, "reported_term", "revised event")
    with sessions() as db:
        assert db.get(Case, case_id).status == "to_be_reviewed"
        assert db.get(CaseRevision, (case_id, 1)) is None
        index = db.scalars(select(IndexingJob).where(IndexingJob.case_id == case_id)).one()
        compare_job = db.get(CaseDedupJob, case_id)
        assert index.completed_at is not None and index.vector_profile == profile
        assert compare_job.revision == profile["revision"] and compare_job.input_revision is None


def test_t24_matched_peer_waits_for_t22_finalization(
    concurrent_sessions, qdrant, policy, monkeypatch
):
    sessions = concurrent_sessions
    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        origin, peer = [setup_case(db, "alpha").id for _ in range(2)]
        db.commit()
    for _ in range(2):
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    entered, release, contender = Event(), Event(), Event()
    persist = case_dedup.persist
    pid = None

    def pause_publication(*args, **kwargs):
        entered.set()
        assert release.wait(15)
        return persist(*args, **kwargs)

    def attempt_save():
        nonlocal pid
        with sessions() as db:
            pid = db.scalar(select(func.pg_backend_pid()))
            contender.set()
            with pytest.raises(HTTPException) as error:
                save_draft(db, peer, "user", uuid4().hex, DraftEdit(expected_version=0))
            assert error.value.detail["code"] == "duplicate_review_blocked"

    monkeypatch.setattr(case_dedup, "persist", pause_publication)
    with ThreadPoolExecutor(max_workers=2) as pool:
        writer = pool.submit(process_comparison, sessions, qdrant, policy)
        try:
            assert entered.wait(10)
            editor = pool.submit(attempt_save)
            assert contender.wait(10)
            assert_waiting_on_postgres(sessions, pid)
        finally:
            release.set()
        assert writer.result(timeout=15)
        editor.result(timeout=15)
    with sessions() as db:
        assert db.get(CaseDedupJob, origin).outcome == "completed"
        assert db.get(CaseDedupJob, peer).input_revision is None


def test_weighted_score_missing_and_inclusive(policy):
    catalog = Catalog([("test alpha", ["syn"], []), ("test beta", ["B"], [])])
    a, b = (
        {"reported_term": " Example  Event ", "patient_age": "12 months"},
        {
            "reported_term": "example event",
            "patient_age": "1 year",
        },
    )
    substances = (catalog.resolve(["test alpha", "B"]), catalog.resolve("syn"))
    score = compare(policy, a, b, substances, -0.5)
    assert score["score"] == pytest.approx(5.5 / 7)
    assert score["coverage"] == 1
    assert score["score"] == compare(policy, b, a, substances[::-1], -0.5)["score"]
    exact = policy.model_copy(update={"threshold": score["score"]})
    assert compare(exact, a, b, substances, -0.5)["matched"]
    assert not compare(policy.model_copy(update={"threshold": 0.79}), a, b, substances, -0.5)[
        "matched"
    ]
    assert score["parameters"]["semantic"]["cosine"] == -0.5
    assert score["parameters"]["active_substance"]["overlap"] == ["test alpha"]
    assert not compare(policy, {}, {}, (catalog.resolve(None),) * 2, 1)["sufficient"]
    inactive = load_policy()
    assert not inactive.active
    assert compare(inactive, {}, {}, substances, 0)["score"] is None


@pytest.mark.parametrize("weights", [{"semantic": -1}, {"semantic": float("inf")}, {"bad": 1}, {}])
def test_invalid_active_weights(policy, weights):
    with pytest.raises(ValueError):
        Policy.model_validate({**policy.model_dump(), "weights": weights})


def test_invalid_cosine_and_age_and_date(policy):
    p = Policy.model_validate(
        {
            **policy.model_dump(),
            "weights": {"patient_age": 1, "event_onset": 1, "patient_sex": 1},
            "onset_tolerance_days": 1,
        }
    )
    unknown = Catalog([]).resolve(None)
    a = {"patient_age": "2 days", "event_onset": "2024-02-29", "patient_sex": "female"}
    b = {"patient_age": "4 days", "event_onset": "2024-03-01", "patient_sex": "unknown"}
    details = compare(p, a, b, (unknown, unknown), 1.0000001)
    assert details["score"] == 1 and details["comparable_count"] == 2
    assert details["parameters"]["patient_sex"]["states"] == ["comparable", "uninterpretable"]
    b.update(patient_age="about 4 days", event_onset="2024-02")
    assert compare(p, a, b, (unknown, unknown), 1)["score"] is None
    with pytest.raises(ValueError, match="cosine"):
        compare(p, a, b, (unknown, unknown), float("nan"))


def test_catalog_no_unverified_alias_certainty():
    catalog = Catalog([("alpha", ["alias", "cross"], []), ("beta", ["cross"], [])])
    assert catalog.resolve(" alias ").keys == {"alpha"}
    assert catalog.resolve("cross").state == "ambiguous"
    assert catalog.resolve("alpha/beta").state == "uninterpretable"
    assert catalog.resolve("").state == "missing"
    assert catalog.resolve(["alpha", "beta"]).keys == {"alpha", "beta"}


def test_qdrant_comparison_and_independent_explanation(sessions, qdrant, policy):
    policy = policy.model_copy(update={"minimum_coverage": 0.4})
    with sessions() as db:
        db.add(Product(active_ingredient="synthetic alpha", brand_names=["brand alpha"]))
        db.add(Product(active_ingredient="synthetic beta"))
        run = SearchRun(trigger="manual", outcome="succeeded", finished_at=datetime.now(UTC))
        db.add(run)
        db.flush()
        run_id = run.id
        a = setup_case(db, "brand alpha", run=run_id)
        b = setup_case(db, "synthetic alpha", article=a.article_id, status="approved", run=run_id)
        c = setup_case(db, "synthetic beta")
        distinct = setup_case(
            db, "synthetic alpha", article=a.article_id, event="different finding"
        )
        other_run = SearchRun(trigger="manual", outcome="succeeded", finished_at=datetime.now(UTC))
        db.add(other_run)
        db.flush()
        other_run_id = other_run.id
        blank = setup_case(db, "synthetic alpha", edited="", run=other_run_id)
        ids = a.id, b.id, c.id, distinct.id, blank.id
        db.commit()

    assert not process_comparison(sessions, qdrant, load_policy())
    for _ in ids:
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    for _ in ids:
        assert process_comparison(sessions, qdrant, policy)

    a_id, b_id, c_id, distinct_id, blank_id = ids
    with sessions() as db:
        candidate = db.scalar(
            select(CaseDuplicateCandidate).where(
                CaseDuplicateCandidate.case_low_id == a_id,
                CaseDuplicateCandidate.case_high_id == b_id,
            )
        )
        assert candidate is not None
        assert db.get(Case, a_id).status == "to_be_reviewed"
        assert db.get(Case, b_id).status == "approved"
        assert db.get(Case, b_id).type == "possible_adverse_case"
        assert db.get(CaseDedupJob, a_id).coverage["excluded"] >= 1
        assert not db.scalar(
            select(CaseDuplicateCandidate.id).where(
                CaseDuplicateCandidate.case_low_id == a_id,
                CaseDuplicateCandidate.case_high_id.in_([c_id, distinct_id]),
            )
        )
        evidence = db.scalar(
            select(CaseDuplicateEvidence).where(CaseDuplicateEvidence.candidate_id == candidate.id)
        )
        assert evidence.search_run_id == candidate.search_run_id == run_id
        assert evidence.details["score"] >= policy.threshold
        key = evidence.id
        explanation = db.scalar(
            select(CaseDuplicateExplanation).where(CaseDuplicateExplanation.evidence_id == key)
        )
        assert explanation.outcome == "pending"
        explanation_id = explanation.id
        blank_evidence = db.scalar(
            select(CaseDuplicateEvidence)
            .join(CaseDuplicateCandidate)
            .where(
                CaseDuplicateCandidate.case_low_id == a_id,
                CaseDuplicateCandidate.case_high_id == blank_id,
            )
        )
        assert blank_evidence.details["parameters"]["reported_term"]["states"] == [
            "comparable",
            "missing",
        ]
        assert [side["search_run_id"] for side in blank_evidence.details["inputs"]] == [
            run_id,
            other_run_id,
        ]
        requeue_comparison(db, a_id)
        event = db.scalar(
            select(AuditEvent).where(
                AuditEvent.case_id == a_id, AuditEvent.action == "case.dedup_requeued"
            )
        )
        assert event.actor_type == "system" and event.search_run_id == run_id
        db.commit()

    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(CaseDuplicateEvidence)
                .where(CaseDuplicateEvidence.candidate_id == candidate.id)
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.action == "case.duplicate_detected",
                    AuditEvent.new_value["evidence_id"].as_integer() == key,
                )
            )
            == 1
        )
        explanation = db.get(CaseDuplicateExplanation, explanation_id)
        explanation.available_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()

    provider = FakeLLM(
        Outcome.UNAVAILABLE,
        {"references": ["injected_value"]},
        {"references": ["reported_term", "semantic"]},
    )
    assert process_explanation(sessions, provider)
    with sessions() as db:
        job = db.get(CaseDuplicateExplanation, explanation_id)
        assert job.outcome == "unavailable"
        assert db.get(CaseDuplicateEvidence, key) is not None
        assert "synthetic event" not in provider.calls[0][1]
        job.available_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()
    assert process_explanation(sessions, provider)
    with sessions() as db:
        job = db.get(CaseDuplicateExplanation, explanation_id)
        assert job.outcome == "invalid_output"
        requeue_explanation(db, explanation_id)
        job.available_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()
    assert process_explanation(sessions, provider)
    with sessions() as db:
        assert db.get(CaseDuplicateExplanation, explanation_id).explanation.startswith(
            "Reported event"
        )
        assert db.get(CaseDuplicateEvidence, key).details["score"] == evidence.details["score"]


class FailingReader(QdrantClient):
    def __init__(self, error):
        super().__init__("http://unused", 8)
        self.error = error

    def vector(self, point_id, revision):
        raise QdrantError(self.error)


@pytest.mark.parametrize("error", ["qdrant_unavailable", "qdrant_http_400"])
def test_error_preserves_population_and_pending_causes(sessions, qdrant, policy, error):
    with sessions() as db:
        a = setup_case(db, "unknown")
        setup_case(db, "unknown")
        pending = setup_case(db, "unknown", queue_index=False)
        enqueue_indexing(db, case_id=pending.id)
        a_id, pending_id = a.id, pending.id
        db.commit()
    for _ in range(2):
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    for _ in range(MAX_ATTEMPTS):
        assert process_comparison(sessions, FailingReader(error), policy)
        with sessions() as db:
            job = db.get(CaseDedupJob, a_id)
            assert job.coverage["included"] >= 2
            assert job.coverage["observed_diagnostics"] == sorted(
                job.coverage["observed_diagnostics"]
            )
            assert {"index_pending", error} <= set(job.coverage["observed_diagnostics"])
            assert pending_id in job.pending_case_ids
            if job.completed_at is not None:
                break
            job.available_at = datetime.now(UTC) - timedelta(seconds=1)
            db.commit()
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        assert job.completed_at is not None
        assert (
            db.scalar(select(IndexingJob.completed_at).where(IndexingJob.case_id == pending_id))
            is None
        )


def test_extended_recovery_low_cosine_and_late_index(sessions, qdrant, policy, monkeypatch):
    monkeypatch.setattr(case_dedup, "BATCH_SIZE", 1)
    with sessions() as db:
        db.add_all([Product(active_ingredient=name) for name in ("alpha", "beta")])
        a, b = setup_case(db, "alpha"), setup_case(db, "beta")
        decoy = setup_case(db, "alpha", event="different synthetic event")
        a_id, b_id, decoy_id = a.id, b.id, decoy.id
        db.commit()
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        assert db.get(CaseDedupJob, a_id).coverage["excluded"] >= 1
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    with sessions() as db:
        revisions = dict(
            db.execute(
                select(IndexingJob.case_id, IndexingJob.vector_profile).where(
                    IndexingJob.case_id.in_([a_id, b_id, decoy_id])
                )
            ).all()
        )
    for key, sign in ((a_id, 1), (b_id, -1), (decoy_id, 1)):
        qdrant.upsert(
            "cases",
            key,
            [sign] + [0] * 7,
            {
                "vector_revision": revisions[key]["revision"],
                "status": "excluded_rejected",
            },
        )
    extended = Policy.model_validate(
        {
            **policy.model_dump(),
            "version": "extended-fixture",
            "retrieval": "extended",
            "threshold": 0.7,
        }
    )
    assert process_comparison(sessions, qdrant, extended)
    with sessions() as db:
        evidence = db.scalar(
            select(CaseDuplicateEvidence)
            .join(CaseDuplicateCandidate)
            .where(
                CaseDuplicateCandidate.case_low_id == a_id,
                CaseDuplicateCandidate.case_high_id == b_id,
            )
        )
        assert evidence.details["parameters"]["semantic"]["cosine"] == -1
        assert evidence.details["score"] >= extended.threshold
        assert not db.scalar(
            select(CaseDuplicateCandidate.id).where(
                CaseDuplicateCandidate.case_low_id == a_id,
                CaseDuplicateCandidate.case_high_id == decoy_id,
            )
        )


def test_migration_0013_preserves_t21_and_immutable_evidence(engines, drop_notification_schema):
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.exc import DBAPIError

    migration = import_module("migrations.versions.0013_case_dedup")
    review_migration = import_module("migrations.versions.0014_duplicate_review")
    with engines[0].connect() as connection, connection.begin() as transaction:
        drop_notification_schema(connection)
        with Operations.context(MigrationContext.configure(connection)):
            review_migration.downgrade()
            migration.downgrade()
            with Session(connection) as db:
                a, b = new_case(db), new_case(db)
                a_id, b_id = a.id, b.id
                article_ids = (a.article_id, b.article_id)
                original_id = db.scalar(
                    text(
                        "INSERT INTO duplicate_candidates "
                        "(article_low_id, article_high_id, origin_article_id, evidence) "
                        "VALUES (:a, :b, :a, jsonb_build_object('synthetic', true)) RETURNING id"
                    ),
                    {"a": article_ids[0], "b": article_ids[1]},
                )
                db.commit()
            migration.upgrade()
        with Session(connection) as db:
            original = db.execute(
                text(
                    "SELECT article_low_id, article_high_id, origin_article_id, evidence "
                    "FROM duplicate_candidates WHERE id = :id"
                ),
                {"id": original_id},
            ).one()
            assert original == (*article_ids, article_ids[0], {"synthetic": True})
            # Only the columns of revision 0013: later ones (T32, 0021) do not exist yet.
            candidate_id = db.scalar(
                insert(CaseDuplicateCandidate)
                .values(case_low_id=a_id, case_high_id=b_id, origin_case_id=a_id)
                .returning(CaseDuplicateCandidate.id)
            )
            evidence = CaseDuplicateEvidence(
                candidate_id=candidate_id,
                origin_case_id=a_id,
                fingerprint=uuid4().hex,
                details={},
            )
            db.add(evidence)
            db.flush()
            with pytest.raises(DBAPIError, match="immutable"), db.begin_nested():
                db.delete(evidence)
                db.flush()
        transaction.rollback()


def test_stale_lease_and_atomic_detection(sessions, qdrant, policy, monkeypatch):
    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        a = setup_case(db, "alpha")
        setup_case(db, "alpha")
        a_id = a.id
        db.commit()
    for _ in range(2):
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")

    original = case_dedup.compare_cases

    def replace_lease(*args):
        result = original(*args)
        with sessions() as db:
            job = db.get(CaseDedupJob, a_id)
            job.lease = "replacement"
            db.commit()
        return result

    monkeypatch.setattr(case_dedup, "compare_cases", replace_lease)
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        assert db.get(CaseDedupJob, a_id).lease == "replacement"
        assert db.scalar(select(CaseDuplicateEvidence.id)) is None
        db.get(CaseDedupJob, a_id).available_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()

    monkeypatch.setattr(case_dedup, "compare_cases", original)
    audit = case_dedup.audit

    def fail_detection(db, action, *args, **kwargs):
        audit(db, action, *args, **kwargs)
        if action == "case.duplicate_detected":
            raise RuntimeError("interrupt after audit flush")

    monkeypatch.setattr(case_dedup, "audit", fail_detection)
    with pytest.raises(RuntimeError, match="interrupt after audit flush"):
        process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        assert db.scalar(select(CaseDuplicateEvidence.id)) is None
        assert db.scalar(select(CaseDuplicateExplanation.id)) is None
        assert (
            db.scalar(
                select(AuditEvent.id).where(
                    AuditEvent.case_id == a_id, AuditEvent.action == "case.duplicate_detected"
                )
            )
            is None
        )
        db.get(CaseDedupJob, a_id).available_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()
    monkeypatch.setattr(case_dedup, "audit", audit)
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        assert db.scalar(select(CaseDuplicateEvidence.id)) is not None


def test_new_revision_recovers_late_case_and_preserves_old_evidence(sessions, qdrant, policy):
    from pathlib import Path

    from agent.indexing import requeue_record

    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        a, b = setup_case(db, "alpha"), setup_case(db, "alpha")
        a_id, b_id = a.id, b.id
        db.commit()
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        assert job.outcome == "deferred" and "index_pending" in job.coverage["diagnostics"]
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    assert process_comparison(sessions, qdrant, policy)
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        old = db.scalar(select(CaseDuplicateEvidence))
        assert old is not None
        assert db.get(CaseDedupJob, a_id).outcome == "completed"
        requeue_record(db, "cases", b_id, Path("unused"))
        db.commit()
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        rows = list(db.scalars(select(CaseDuplicateEvidence)))
        assert len(rows) == 2 and {row.candidate_id for row in rows} == {old.candidate_id}
        assert db.get(CaseDuplicateEvidence, old.id).details == old.details


def test_concurrent_indexing_and_detection(engines, qdrant, policy, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.duplicate_rules import clinical_blocked, pair_responsibility

    database = f"t22_test_{uuid4().hex}"
    owner = engines[0]
    with owner.connect().execution_options(isolation_level="AUTOCOMMIT") as admin:
        admin.execute(text(f"CREATE DATABASE {database}"))
        dedicated = create_engine(owner.url.set(database=database))
        try:
            with monkeypatch.context() as environment:
                environment.setenv("DB_NAME", database)
                environment.setenv("DB_USER", owner.url.username)
                environment.setenv("DB_PASSWORD", owner.url.password)
                command.upgrade(Config("alembic.ini"), "head")
            sessions = sessionmaker(bind=dedicated)
            with sessions() as db:
                db.execute(text("ALTER TABLE cases ALTER COLUMN id RESTART WITH 2000000000"))
                db.add(Product(active_ingredient="alpha"))
                a = setup_case(db, "alpha")
                setup_case(db, "alpha", article=a.article_id)
                db.commit()

            embedding_barrier, read_barrier = Barrier(2), Barrier(2)

            class OverlappingEmbeddings(FakeEmbeddings):
                def embed(self, texts):
                    embedding_barrier.wait(timeout=10)
                    return super().embed(texts)

            def index():
                assert process_next(sessions, OverlappingEmbeddings(), qdrant, "fixture-space")

            class OverlappingReader(QdrantClient):
                def vector(self, point_id, revision):
                    read_barrier.wait(timeout=10)
                    return super().vector(point_id, revision)

            def compare_job():
                assert process_comparison(
                    sessions, OverlappingReader(qdrant.url, qdrant.dimensions), policy
                )

            with ThreadPoolExecutor(max_workers=2) as pool:
                for work in (index, compare_job):
                    futures = [pool.submit(work), pool.submit(work)]
                    for future in futures:
                        future.result(timeout=30)
            with sessions() as db:
                assert db.scalar(select(func.count()).select_from(CaseDuplicateCandidate)) == 1
                candidate = db.scalars(select(CaseDuplicateCandidate)).one()
                assignment = pair_responsibility(db, candidate.id)
                assert assignment.reason == "ambiguous_creation_provenance"
                assert assignment.low_blocked and assignment.high_blocked
                assert set(db.scalars(select(Case.id).where(clinical_blocked()))) == {
                    candidate.case_low_id,
                    candidate.case_high_id,
                }
                assert db.scalar(select(func.count()).select_from(CaseDuplicateEvidence)) == 1
                assert db.scalar(select(func.count()).select_from(CaseDuplicateExplanation)) == 1
                assert (
                    db.scalar(
                        select(func.count())
                        .select_from(AuditEvent)
                        .where(AuditEvent.action == "case.duplicate_detected")
                    )
                    == 1
                )
        finally:
            dedicated.dispose()
            admin.execute(text(f"DROP DATABASE {database}"))


@pytest.mark.parametrize("source_value", [None, "ambiguous brand", "alpha/beta"])
def test_primary_uncertain_source_covers_whole_population(sessions, qdrant, policy, source_value):
    p = policy.model_copy(update={"minimum_coverage": 0.4})
    with sessions() as db:
        db.add_all(
            [
                Product(active_ingredient="alpha", brand_names=["ambiguous brand"]),
                Product(active_ingredient="beta", brand_names=["ambiguous brand"]),
            ]
        )
        a = setup_case(db, source_value)
        b = setup_case(db, "beta")
        a_id, b_id = a.id, b.id
        db.commit()
    for _ in range(2):
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    assert process_comparison(sessions, qdrant, p)
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        assert job.coverage["included"] >= 1 and job.coverage["excluded"] == 0
        assert (
            db.scalar(
                select(CaseDuplicateCandidate.id).where(
                    CaseDuplicateCandidate.case_low_id == a_id,
                    CaseDuplicateCandidate.case_high_id == b_id,
                )
            )
            is not None
        )


def test_terminal_work_reopens_once_for_new_policy(sessions, qdrant, policy):
    with sessions() as db:
        a = setup_case(db, "unresolved")
        b = setup_case(db, "unresolved", queue_index=False)
        a_id, b_id = a.id, b.id
        db.commit()
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    assert process_comparison(sessions, qdrant, policy)
    assert not process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        assert job.outcome == "partial"
        assert job.coverage["diagnostics"]["index_job_missing"] >= 1
        assert not db.scalar(
            select(CaseDuplicateCandidate.id).where(
                CaseDuplicateCandidate.case_low_id == a_id,
                CaseDuplicateCandidate.case_high_id == b_id,
            )
        )
    revised = policy.model_copy(update={"version": "fixture-policy-v2", "retrieval": "extended"})
    assert process_comparison(sessions, qdrant, revised)
    assert not process_comparison(sessions, qdrant, revised)
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        assert job.attempts == 1 and job.coverage["retrieval"] == "extended"


def test_explanation_provider_has_one_request_budget():
    import json

    import httpx
    from test_llm import PROMPT, Service

    from agent.case_duplicate_explanation import ExplanationOutput, render_explanation
    from agent.prompt_registry import load_prompt
    from agent.providers import LLMError

    assert load_prompt("case_duplicate_explanation", 1).version == (
        case_dedup.EXPLANATION_PROMPT_VERSION
    )
    service = Service(httpx.Response(503))
    with pytest.raises(LLMError) as error:
        service.client().generate(PROMPT, "synthetic input", ExplanationOutput)
    assert error.value.outcome == Outcome.UNAVAILABLE
    assert len(service.requests) == 1 and service.waits == []
    assert json.loads(service.requests[0].content)["max_output_tokens"] == 512
    with pytest.raises(ValueError):
        ExplanationOutput.model_validate({"references": ["Age differs and it is a duplicate"]})
    evidence = {"reported_term": {"outcome": "agreement"}, "semantic": {"outcome": "gap"}}
    with pytest.raises(ValueError, match="omits"):
        render_explanation(ExplanationOutput(references=["reported_term"]), evidence)
    with pytest.raises(ValueError, match="references"):
        render_explanation(ExplanationOutput(references=["reported_term"] * 2), evidence)


def test_unverified_historical_revision_and_stale_points_are_coverage_gaps(
    sessions, qdrant, policy
):
    with sessions() as db:
        a = setup_case(db, "legacy comparison")
        b = setup_case(db, "legacy comparison", queue_index=False)
        db.add(IndexingJob(case_id=b.id, completed_at=datetime.now(UTC)))
        a_id, b_id = a.id, b.id
        db.commit()
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    qdrant.upsert("cases", b_id, [1] * 8, {"vector_revision": "unverified"})
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        assert job.outcome == "partial"
        assert job.coverage["diagnostics"]["vector_profile_unverified"] >= 1
        assert db.scalar(select(CaseDuplicateCandidate.id)) is None
        requeue_comparison(db, a_id)
        db.commit()
    assert process_comparison(sessions, qdrant, policy, expected_space="new-space")
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        assert job.coverage["diagnostics"]["vector_profile_incompatible"] >= 1
        assert db.scalar(select(CaseDuplicateCandidate.id)) is None


def test_valid_batch_survives_later_qdrant_failure(sessions, qdrant, policy, monkeypatch):
    monkeypatch.setattr(case_dedup, "BATCH_SIZE", 1)
    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        a, b = setup_case(db, "alpha"), setup_case(db, "alpha")
        c = setup_case(db, "alpha")
        a_id, b_id, c_id = a.id, b.id, c.id
        db.commit()
    for _ in range(3):
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")

    class PartialReader(QdrantClient):
        def scores(self, point_id, vector, targets):
            if c_id in targets:
                raise QdrantError("qdrant_http_400")
            return super().scores(point_id, vector, targets)

    assert process_comparison(sessions, PartialReader(qdrant.url, qdrant.dimensions), policy)
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        assert job.outcome == "partial" and job.completed_at is not None
        assert job.coverage["evaluated"] == 1
        assert job.coverage["unevaluated"] == 1
        assert (
            db.scalar(
                select(CaseDuplicateEvidence.id)
                .join(CaseDuplicateCandidate)
                .where(
                    CaseDuplicateCandidate.case_low_id == a_id,
                    CaseDuplicateCandidate.case_high_id == b_id,
                )
            )
            is not None
        )


def test_exact_weights_keep_tiny_comparable_weight_and_boundaries(policy):
    p = Policy.model_validate(
        {
            **policy.model_dump(),
            "weights": {"reported_term": 1e-300, "patient_sex": 1e300},
            "minimum_count": 1,
            "minimum_coverage": 0.0,
            "threshold": 1.0,
        }
    )
    unknown = Catalog([]).resolve(None)
    a = {"reported_term": "Synthetic event"}
    result = compare(p, a, a, (unknown, unknown), 0.0)
    assert result["score"] == 1.0 and result["matched"]
    assert result["comparable_count"] == 1

    common = {"reported_term": 3.0, "semantic": 7.0}
    policy_data = {
        **policy.model_dump(),
        "weights": common,
        "threshold": 0.3,
        "minimum_coverage": 1.0,
    }
    for scale in (1e-100, 1.0, 1e100):
        p = Policy.model_validate(
            {
                **policy_data,
                "weights": {key: scale * value for key, value in common.items()},
            }
        )
        score = compare(p, a, a, (unknown, unknown), 0.0)
        assert score["score"] == pytest.approx(0.3)
    p = Policy.model_validate(policy_data)
    assert compare(p, a, a, (unknown, unknown), 0.0)["matched"]
    assert not compare(
        p.model_copy(update={"threshold": 0.30000000000000004}), a, a, (unknown, unknown), 0.0
    )["matched"]


@pytest.mark.parametrize("value", ["not reported", "---", "N/A", "123"])
def test_non_event_text_is_not_positive_evidence(policy, value):
    missing = Catalog([]).resolve(None)
    result = compare(
        policy, {"reported_term": value}, {"reported_term": value}, (missing, missing), 0.0
    )
    assert result["parameters"]["reported_term"]["states"] == ["uninterpretable", "uninterpretable"]
    assert result["parameters"]["reported_term"]["similarity"] is None


def test_catalog_unicode_collision_stays_ambiguous():
    catalog = Catalog([("Stra\u00dfe", [], []), ("STRASSE", [], [])])
    assert catalog.resolve("strasse").state == "ambiguous"
    assert catalog.version == Catalog([("STRASSE", [], []), ("Stra\u00dfe", [], [])]).version


def test_explanation_keeps_every_material_gap():
    from agent.case_duplicate_explanation import ExplanationOutput, render_explanation

    output = ExplanationOutput(references=["reported_term", "patient_sex", "active_substance"])
    rendered = render_explanation(
        output,
        {
            "reported_term": {"outcome": "agreement"},
            "patient_sex": {"outcome": "discordance"},
            "event_onset": {"outcome": "discordance"},
            "active_substance": {"outcome": "gap"},
            "patient_age": {"outcome": "gap"},
        },
    )
    assert "Event onset differs" in rendered
    assert "Age could not be compared" in rendered


@pytest.mark.parametrize("change_snapshot", [False, True])
def test_budget_continuation_reaches_tail_with_real_qdrant(
    sessions, qdrant, policy, monkeypatch, change_snapshot
):
    from types import SimpleNamespace

    monkeypatch.setattr(case_dedup, "BATCH_SIZE", 1)
    monkeypatch.setattr(case_dedup, "NETWORK_BUDGET_SECONDS", 0.5)
    clock = SimpleNamespace(value=0.0)
    monkeypatch.setattr(case_dedup, "time", SimpleNamespace(monotonic=lambda: clock.value))
    visited = []

    class MeteredReader(QdrantClient):
        def scores(self, point_id, vector, targets):
            visited.extend(targets)
            result = super().scores(point_id, vector, targets)
            clock.value += 1
            return result

    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        ids = [setup_case(db, "alpha").id for _ in range(5)]
        db.commit()
    for _ in ids:
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    steps = ([1] if change_snapshot else []) + list(range(1, len(ids)))
    for position, step in enumerate(steps):
        with sessions() as db:
            if change_snapshot and position == 1:
                onset = db.scalar(
                    select(CaseSchema.id).where(CaseSchema.field_key == "event_onset")
                )
                db.add(CaseField(case_id=ids[-1], field_id=onset, operator_value="2024-02-29"))
            job = db.get(CaseDedupJob, ids[0])
            job.available_at = datetime.now(UTC) - timedelta(minutes=5)
            db.commit()
        assert process_comparison(sessions, MeteredReader(qdrant.url, qdrant.dimensions), policy)
        with sessions() as db:
            job = db.get(CaseDedupJob, ids[0])
            assert job.coverage["evaluated"] == job.coverage["matches"] == step
            if step < len(ids) - 1:
                assert job.coverage["continuation"]["offset"] == step
                assert job.completed_at is None
            else:
                assert job.outcome == "completed" and job.coverage["unevaluated"] == 0
                assert "continuation" not in job.coverage
    assert visited == ([ids[1]] if change_snapshot else []) + ids[1:]
    with sessions() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(CaseDuplicateCandidate)
                .where(
                    CaseDuplicateCandidate.case_low_id == ids[0],
                )
            )
            == len(ids) - 1
        )


def test_clinical_change_without_new_vector_and_normalized_replay(sessions, qdrant, policy):
    p = Policy.model_validate(
        {
            **policy.model_dump(),
            "weights": {**policy.weights, "event_onset": 1.0, "patient_sex": 0.0},
            "onset_tolerance_days": 10.0,
        }
    )
    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        ids = [setup_case(db, "alpha").id for _ in range(2)]
        field_ids = dict(db.execute(select(CaseSchema.field_key, CaseSchema.id)).all())
        db.commit()
    for _ in ids:
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    for _ in ids:
        assert process_comparison(sessions, qdrant, p)
    with sessions() as db:
        profile = db.scalar(select(IndexingJob.vector_profile).where(IndexingJob.case_id == ids[0]))
        db.add_all(
            [
                CaseField(
                    case_id=key, field_id=field_ids["event_onset"], operator_value="2024-02-29"
                )
                for key in ids
            ]
        )
        requeue_comparison(db, ids[0])
        db.commit()
    assert process_comparison(sessions, qdrant, p)
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(CaseDuplicateEvidence)) == 2
        assert (
            db.scalar(select(IndexingJob.vector_profile).where(IndexingJob.case_id == ids[0]))
            == profile
        )
        field = db.get(CaseField, (ids[0], field_ids["event_onset"]))
        field.operator_value = " 2024-02-29 "
        requeue_comparison(db, ids[0])
        db.commit()
    assert process_comparison(sessions, qdrant, p)
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(CaseDuplicateEvidence)) == 2
        db.get(CaseField, (ids[0], field_ids["reported_term"])).operator_value = "changed event"
        requeue_comparison(db, ids[0])
        db.commit()
    assert process_comparison(sessions, qdrant, p)
    with sessions() as db:
        assert db.get(CaseDedupJob, ids[0]).coverage["diagnostics"]["case_input_changed"] >= 1
        assert db.scalar(select(func.count()).select_from(CaseDuplicateEvidence)) == 2


def test_index_rejects_case_edited_during_embedding(sessions, qdrant):
    with sessions() as db:
        case_id = setup_case(db, "alpha").id
        field_id = db.scalar(select(CaseSchema.id).where(CaseSchema.field_key == "reported_term"))
        db.commit()

    class EditingEmbeddings(FakeEmbeddings):
        def embed(self, texts):
            with sessions() as db:
                db.get(CaseField, (case_id, field_id)).operator_value = "fresh synthetic event"
                db.commit()
            return super().embed(texts)

    assert process_next(sessions, EditingEmbeddings(), qdrant, "fixture-space")
    with sessions() as db:
        job = db.scalar(select(IndexingJob).where(IndexingJob.case_id == case_id))
        assert job.completed_at is None and job.vector_profile is None
        assert job.last_error == "case_input_changed"
        job.available_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    with sessions() as db:
        job = db.scalar(select(IndexingJob).where(IndexingJob.case_id == case_id))
        assert job.completed_at is not None
        assert db.get(CaseDedupJob, case_id).revision == job.vector_profile["revision"]


def test_real_qdrant_population_exceeds_production_batch_size(qdrant, policy):
    from hashlib import sha256

    import httpx

    from agent.case_dedup import BATCH_SIZE, CaseSnapshot, compare_cases
    from agent.indexing import case_document_values

    base_id = 3_000_000_000
    catalog = Catalog([("alpha", [], [])])
    cases, points = {}, []
    for index in range(BATCH_SIZE + 2):
        case_id = base_id + index
        match = index in {0, BATCH_SIZE + 1}
        values = {
            "active_substance": "alpha",
            "reported_term": "matching synthetic event" if match else "different synthetic event",
            "patient_age": "24 years",
        }
        summary, _ = case_document_values(case_id, case_id, "to_be_reviewed", values)
        revision = uuid4().hex
        profile = {
            "version": "case-index-v1",
            "preprocessing": "case-document-v1",
            "space": "batch-fixture",
            "model": "fake-embeddings",
            "dimensions": 8,
            "revision": revision,
            "input_hash": sha256(summary.encode()).hexdigest(),
        }
        cases[case_id] = CaseSnapshot(
            case_id,
            case_id,
            "to_be_reviewed",
            None,
            profile,
            "indexed",
            values,
        )
        points.append(
            {
                "id": case_id,
                "vector": [-1 if index == BATCH_SIZE + 1 else 1] + [0] * 7,
                "payload": {"vector_revision": revision},
            }
        )
    qdrant.upsert("cases", base_id, points[0]["vector"], points[0]["payload"])
    with httpx.Client(base_url=qdrant.url, trust_env=False) as client:
        response = client.put("/collections/cases/points?wait=true", json={"points": points[1:]})
        response.raise_for_status()
        assert response.json()["result"]["status"] == "completed"
    matches, coverage, pending, _ = compare_cases(cases, cases[base_id], catalog, qdrant, policy)
    assert not pending and not coverage["diagnostics"]
    assert coverage["evaluated"] == BATCH_SIZE + 1
    assert list(matches) == [base_id + BATCH_SIZE + 1]
    assert matches[base_id + BATCH_SIZE + 1]["parameters"]["semantic"]["cosine"] == -1


def test_exhausted_claim_preserves_pending_peer_and_consumes_wakeup(sessions, qdrant, policy):
    from agent.article_dedup import fingerprint

    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        a_id, b_id = [setup_case(db, "alpha").id for _ in range(2)]
        db.commit()
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        job.policy_hash = fingerprint(policy.model_dump())
        job.attempts = MAX_ATTEMPTS
        job.pending_case_ids = [b_id]
        job.available_at = datetime.now(UTC) - timedelta(minutes=5)
        job.lease = "expired"
        db.commit()
    assert process_comparison(sessions, qdrant, policy)
    assert not process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        assert db.get(CaseDedupJob, a_id).pending_case_ids == [b_id]
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    with sessions() as db:
        # Simulate the peer having no reverse comparison job to recover this pair.
        db.delete(db.get(CaseDedupJob, b_id))
        db.commit()
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        assert db.get(CaseDedupJob, a_id).pending_case_ids == []
        assert (
            db.scalar(
                select(CaseDuplicateCandidate.id).where(
                    CaseDuplicateCandidate.case_low_id == a_id,
                    CaseDuplicateCandidate.case_high_id == b_id,
                )
            )
            is not None
        )
    assert not process_comparison(sessions, qdrant, policy)


def test_late_qdrant_overwrite_recovers_with_targeted_reindex(sessions, qdrant, policy):
    from pathlib import Path

    from agent.indexing import requeue_record

    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        a_id, b_id = [setup_case(db, "alpha").id for _ in range(2)]
        db.commit()
    for _ in range(2):
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    with sessions() as db:
        index = db.scalar(select(IndexingJob).where(IndexingJob.case_id == b_id))
        old_revision = index.vector_profile["revision"]
        requeue_record(db, "cases", b_id, Path("unused"))
        db.commit()
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    # Apply the old request after the newer write and commit.
    qdrant.upsert("cases", b_id, [1] * 8, {"vector_revision": old_revision})
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        assert job.coverage["diagnostics"]["point_revision_mismatch"] >= 1
        assert db.scalar(select(CaseDuplicateEvidence.id)) is None
        index = db.scalar(select(IndexingJob).where(IndexingJob.case_id == b_id))
        assert index.completed_at is not None and index.vector_profile["revision"] != old_revision
        requeue_record(db, "cases", b_id, Path("unused"))
        db.commit()
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        assert db.scalar(select(CaseDuplicateEvidence.id)) is not None
        index = db.scalar(select(IndexingJob).where(IndexingJob.case_id == b_id))
        revision = index.vector_profile["revision"]
    with qdrant.reader("cases") as reader:
        assert reader.vector(b_id, revision)


def test_structured_operator_substance_is_in_versioned_embedding(sessions, qdrant, policy):
    from agent.indexing import case_document_values, case_preprocessing

    with sessions() as db:
        db.add_all([Product(active_ingredient="alpha"), Product(active_ingredient="beta")])
        a_id = setup_case(db, "alpha").id
        b_id = setup_case(db, "alpha").id
        key = db.scalar(select(CaseSchema.id).where(CaseSchema.field_key == "active_substance"))
        db.get(CaseField, (a_id, key)).operator_value = ["beta", "alpha", "alpha"]
        db.commit()

    inputs = []

    class CapturingEmbeddings(FakeEmbeddings):
        def embed(self, texts):
            inputs.extend(texts)
            return super().embed(texts)

    for _ in range(2):
        assert process_next(sessions, CapturingEmbeddings(), qdrant, "fixture-space")
    assert 'Active substance: ["alpha", "beta"]' in inputs[0]
    assert "Active substance: alpha" in inputs[1]
    with sessions() as db:
        profiles = dict(db.execute(select(IndexingJob.case_id, IndexingJob.vector_profile)).all())
        assert profiles[a_id]["preprocessing"] == "case-document-v2"
        assert profiles[b_id]["preprocessing"] == "case-document-v1"
        assert profiles[a_id]["input_hash"] != profiles[b_id]["input_hash"]
    assert process_comparison(sessions, qdrant, policy)
    with sessions() as db:
        evidence = db.scalar(select(CaseDuplicateEvidence))
        assert evidence.details["parameters"]["active_substance"]["similarity"] == 0.5
    for value in ([], ["alpha", ""], ["alpha", 1]):
        assert case_preprocessing(value) == "case-document-v1"
        summary, _ = case_document_values(1, 1, "approved", {"active_substance": value})
        assert summary == ""
    summary, _ = case_document_values(1, 1, "approved", {"active_substance": ["alpha"]})
    assert summary == 'Active substance: ["alpha"]'


@pytest.mark.parametrize("reindex_peer", [False, True])
def test_snapshot_evidence_survives_concurrent_status_and_field_changes(
    sessions, qdrant, policy, monkeypatch, reindex_peer
):
    from pathlib import Path

    from agent.indexing import requeue_record

    p = Policy.model_validate(
        {
            **policy.model_dump(),
            "weights": {**policy.weights, "event_onset": 1.0},
            "onset_tolerance_days": 3.0,
        }
    )
    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        a_id, b_id = [setup_case(db, "alpha").id for _ in range(2)]
        onset = db.scalar(select(CaseSchema.id).where(CaseSchema.field_key == "event_onset"))
        db.add_all(
            [
                CaseField(case_id=key, field_id=onset, operator_value="2024-02-29")
                for key in (a_id, b_id)
            ]
        )
        db.commit()
    for _ in range(2):
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    original = case_dedup.compare_cases

    def change_after_read(*args):
        result = original(*args)
        with sessions() as db:
            db.get(CaseField, (a_id, onset)).operator_value = "2024-03-20"
            peer_field = db.get(CaseField, (b_id, onset))
            peer_field.operator_value = None
            peer_field.ai_value = "2024-03-01"
            peer_field.passage = [{"block_index": 7, "locations": []}]
            db.scalar(select(Product).where(Product.active_ingredient == "alpha")).synonyms = [
                "synthetic catalog change"
            ]
            if reindex_peer:
                requeue_record(db, "cases", b_id, Path("unused"))
            db.get(Case, b_id).status = "approved"
            db.commit()
        if reindex_peer:
            assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
        return result

    monkeypatch.setattr(case_dedup, "compare_cases", change_after_read)
    assert process_comparison(sessions, qdrant, p)
    monkeypatch.setattr(case_dedup, "compare_cases", original)
    assert process_comparison(sessions, qdrant, p)
    with sessions() as db:
        history = db.scalars(select(CaseDuplicateEvidence).order_by(CaseDuplicateEvidence.id)).all()
        assert len(history) == 2
        old, new = history
        assert old.candidate_id == new.candidate_id
        assert old.details["case_statuses"][str(b_id)] == "to_be_reviewed"
        assert new.details["case_statuses"][str(b_id)] == "approved"
        assert old.details["parameters"]["event_onset"]["similarity"] == 1
        assert new.details["parameters"]["event_onset"]["similarity"] == 0
        assert (old.details["profiles"] != new.details["profiles"]) == reindex_peer
        assert old.details["catalog_version"] != new.details["catalog_version"]
        assert old.details["references"][1]["event_onset"]["source"] == "operator"
        assert new.details["references"][1]["event_onset"]["source"] == "ai"
        assert old.details["input_fingerprints"] != new.details["input_fingerprints"]


def test_zero_semantic_weight_still_requires_verified_point(sessions, qdrant, policy):
    p = Policy.model_validate(
        {
            **policy.model_dump(),
            "weights": {"reported_term": 4.0, "active_substance": 1.0},
        }
    )
    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        setup_case(db, "alpha")
        setup_case(db, "alpha", queue_index=False)
        db.commit()
    assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    assert process_comparison(sessions, qdrant, p)
    with sessions() as db:
        assert db.scalar(select(CaseDuplicateCandidate.id)) is None
        job = db.scalar(select(CaseDedupJob))
        assert job.coverage["evaluated"] == 0 and job.coverage["unevaluated"] >= 1


def test_cursor_survives_later_batch_error_and_crash(sessions, qdrant, policy, monkeypatch):
    monkeypatch.setattr(case_dedup, "BATCH_SIZE", 1)
    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        a_id, b_id, c_id = [setup_case(db, "alpha").id for _ in range(3)]
        db.commit()
    for _ in range(3):
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")
    visited = []

    class Reader(QdrantClient):
        def scores(self, point_id, vector, targets):
            visited.extend(targets)
            if visited == [b_id, c_id]:
                raise QdrantError("qdrant_unavailable")
            return super().scores(point_id, vector, targets)

    reader = Reader(qdrant.url, qdrant.dimensions)
    assert process_comparison(sessions, reader, policy)
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        assert job.coverage["continuation"]["offset"] == 1
        assert job.coverage["evaluated"] == 1 and job.coverage["unevaluated"] == 1
        job.available_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()
    original = case_dedup.compare_cases

    def crash_after_query(*args):
        original(*args)
        raise RuntimeError("interrupted before checkpoint")

    monkeypatch.setattr(case_dedup, "compare_cases", crash_after_query)
    with pytest.raises(RuntimeError, match="interrupted before checkpoint"):
        process_comparison(sessions, reader, policy)
    monkeypatch.setattr(case_dedup, "compare_cases", original)
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        assert job.coverage["evaluated"] == 1
        assert db.scalar(select(func.count()).select_from(CaseDuplicateEvidence)) == 1
        job.available_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()
    assert process_comparison(sessions, reader, policy)
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        assert job.outcome == "completed" and job.coverage["evaluated"] == 2
        assert job.coverage["unevaluated"] == 0
        assert db.scalar(select(func.count()).select_from(CaseDuplicateEvidence)) == 2
    assert visited == [b_id, c_id, c_id, c_id]


def test_first_crash_checkpoints_pending_dependency(sessions, qdrant, policy):
    with sessions() as db:
        db.add(Product(active_ingredient="alpha"))
        a_id, _, pending_id = [setup_case(db, "alpha").id for _ in range(3)]
        db.commit()
    for _ in range(2):
        assert process_next(sessions, FakeEmbeddings(), qdrant, "fixture-space")

    class InterruptedReader(QdrantClient):
        def vector(self, point_id, revision):
            raise RuntimeError("interrupted during first remote read")

    with pytest.raises(RuntimeError, match="first remote read"):
        process_comparison(sessions, InterruptedReader(qdrant.url, qdrant.dimensions), policy)
    with sessions() as db:
        job = db.get(CaseDedupJob, a_id)
        assert job.pending_case_ids == [pending_id]
        assert job.lease is not None
        assert job.coverage is None


def test_t24_terminal_decisions_during_clinical_poll(concurrent_sessions, monkeypatch):
    from queue import Queue

    from agent import duplicate_pause
    from app.clinical_decisions import Approval, Rejection, approve_case, reject_case
    from app.config import Settings
    from app.duplicate_decisions import DecisionRequest, decide
    from app.duplicate_detail import view
    from app.models import DuplicateObligation, DuplicatePause

    sessions = concurrent_sessions
    settings = Settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32)
    with sessions() as db:
        incoming = setup_case(db, "alpha", queue_index=False)
        incoming.synthetic_fixture = True
        approval_id = incoming.id
        rejection_id = setup_case(db, "alpha", article=incoming.article_id, queue_index=False).id
        excluded = setup_case(db, "alpha", article=incoming.article_id, queue_index=False)
        external = setup_case(db, "alpha", status="approved", queue_index=False)
        candidate = CaseDuplicateCandidate(
            case_low_id=excluded.id,
            case_high_id=external.id,
            origin_case_id=excluded.id,
        )
        run = SearchRun(trigger="manual", finished_at=datetime.now(UTC), outcome="succeeded")
        db.add_all([candidate, run])
        db.flush()
        pause = DuplicatePause(
            article_id=incoming.article_id,
            search_run_id=run.id,
            kind="clinical",
            state="waiting",
            available_at=datetime.now(UTC),
        )
        db.add(pause)
        db.flush()
        pause_id, candidate_id = pause.id, candidate.id
        db.add_all(
            DuplicateObligation(pause_id=pause_id, cycle=1, clinical_case_id=item)
            for item in (approval_id, rejection_id, excluded.id)
        )
        confirmation = DecisionRequest(
            outcome="confirmed",
            excluded_case_id=excluded.id,
            justification="Synthetic exclusion",
            review_version=view(db, "case", candidate).review_version,
        )
        db.flush()
        approval = Approval(expected_version=0, justification="Synthetic approval", attested=True)
        with pytest.raises(HTTPException) as disclosure, db.begin_nested():
            approve_case(db, approval_id, "user", uuid4().hex, approval, settings)
        approval = approval.model_copy(
            update={"coverage_token": disclosure.value.detail["coverage_token"]}
        )
        db.commit()

    polling, release = Event(), Event()
    contenders = Queue()
    resolve = duplicate_pause.resolve_obligations

    def pause_poll(*args):
        polling.set()
        assert release.wait(15)
        return resolve(*args)

    def decide_case(command):
        with sessions() as db:
            contenders.put(db.scalar(select(func.pg_backend_pid())))
            if command == "approve":
                approve_case(db, approval_id, "user", uuid4().hex, approval, settings)
            elif command == "reject":
                reject_case(
                    db,
                    rejection_id,
                    "user",
                    uuid4().hex,
                    Rejection(expected_version=0, reason="Synthetic rejection"),
                )
            else:
                decide(db, "case", candidate_id, "user", uuid4().hex, confirmation)
            db.commit()

    with monkeypatch.context() as patch:
        patch.setattr(duplicate_pause, "resolve_obligations", pause_poll)
        with ThreadPoolExecutor(max_workers=4) as pool:
            poll = pool.submit(duplicate_pause.claim_pause, sessions)
            try:
                assert polling.wait(10)
                decisions = [
                    pool.submit(decide_case, command)
                    for command in ("approve", "reject", "exclude")
                ]
                for _ in decisions:
                    assert_waiting_on_postgres(sessions, contenders.get(timeout=10))
            finally:
                release.set()
            assert poll.result(timeout=15) is None
            for decision in decisions:
                decision.result(timeout=15)
    claim = duplicate_pause.claim_pause(sessions)
    assert claim is not None and claim[0] == pause_id
    assert duplicate_pause.claim_pause(sessions) is None
    with sessions() as db:
        assert set(
            db.scalars(
                select(DuplicateObligation.resolution).where(
                    DuplicateObligation.pause_id == pause_id
                )
            )
        ) == {"approved", "excluded_rejected", "excluded_duplicate"}
