"""T23 contracts on PostgreSQL, through the regular authenticated API."""

from contextlib import contextmanager
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from agent.duplicate_pause import resolve_obligations
from app import auth, case_routes, dashboard_routes, duplicate_decisions, duplicate_routes
from app.main import app
from app.models import (
    Article,
    AuditEvent,
    Case,
    CaseDuplicateCandidate,
    CaseDuplicateEvidence,
    CaseDuplicateExplanation,
    CaseField,
    CaseSchema,
    DuplicateCandidate,
    DuplicateDecision,
    DuplicateObligation,
    DuplicatePause,
    SearchRun,
    Source,
)


@pytest.fixture
def review(engines, monkeypatch):
    monkeypatch.setenv("DEMO_PASSPHRASE", "duplicate-test")
    monkeypatch.setenv("JWT_SECRET", "x" * 32)
    with engines[1].connect() as connection, connection.begin() as tx:

        @contextmanager
        def session():
            with Session(connection, join_transaction_mode="create_savepoint") as db:
                yield db

        for module in (auth, case_routes, dashboard_routes, duplicate_routes):
            monkeypatch.setattr(module, "get_session", session)
        with session() as db:
            client = TestClient(app)
            assert (
                client.post(
                    "/auth/login",
                    json={
                        "role": "user",
                        "passphrase": "duplicate-test",
                    },
                ).status_code
                == 200
            )
            yield db, client
        tx.rollback()


def cases(db, *states):
    source = Source(name=uuid4().hex)
    db.add(source)
    db.flush()
    result = []
    for state in states:
        article = Article(
            source_id=source.id,
            title=uuid4().hex,
            discovered_at=datetime.now(UTC),
            status="cases_created",
        )
        db.add(article)
        db.flush()
        item = Case(
            article_id=article.id,
            type="possible_adverse_case",
            status=state,
            day_zero=date.today(),
        )
        db.add(item)
        db.flush()
        result.append(item)
    return result


def pair(db, origin, peer):
    low, high = sorted([origin.id, peer.id])
    item = CaseDuplicateCandidate(case_low_id=low, case_high_id=high, origin_case_id=origin.id)
    db.add(item)
    db.flush()
    return item


def path(item):
    return f"/duplicates/case/{item.id}"


def decision(client, url, outcome="dismissed", excluded=None, key=None, version=None, **extra):
    if version is None:
        detail = client.get(url)
        assert detail.status_code == 200, detail.text
        version = detail.json()["review_version"]
    return client.post(
        f"{url}/decisions",
        headers={"Idempotency-Key": key or uuid4().hex, **extra.pop("headers", {})},
        json={
            "outcome": outcome,
            "excluded_case_id": excluded,
            "review_version": version,
            "justification": extra.pop("justification", "Synthetic review"),
            **extra,
        },
    )


def test_confirm_preserves_approved_case_and_history(review):
    db, client = review
    incoming, older, other = cases(db, "in_progress", "approved", "to_be_reviewed")
    candidate = pair(db, incoming, older)
    residual = pair(db, other, incoming)
    run = SearchRun(trigger="manual", finished_at=datetime.now(UTC), outcome="succeeded")
    db.add(run)
    db.flush()
    pause = DuplicatePause(article_id=other.article_id, search_run_id=run.id, state="waiting")
    db.add(pause)
    db.flush()
    obligation = DuplicateObligation(pause_id=pause.id, case_candidate_id=residual.id, cycle=1)
    db.add(obligation)
    db.commit()

    url = path(candidate)
    candidate_view = client.get(url).json()
    assert candidate_view["exclusion_options"] == [incoming.id]
    assert client.get(f"/cases/{incoming.id}").status_code == 404
    assert client.get(f"/cases/{older.id}").status_code == 200
    before = client.get("/dashboard").json()
    assert decision(client, url, "confirmed", older.id).status_code == 409
    assert decision(client, url, "confirmed", other.id).status_code == 422
    version = candidate_view["review_version"]
    key = uuid4().hex
    saved = decision(client, url, "confirmed", incoming.id, key, version)
    assert saved.status_code == 200, saved.text
    result = saved.json()
    assert result["transition"]["previous_status"] == "in_progress"
    assert result["retained_case_id"] == older.id
    assert decision(client, url, "confirmed", incoming.id, key, version).json() == result
    assert decision(client, url, key=key, version=version).status_code == 409
    assert client.get(path(residual)).json()["state"] == "unavailable"
    assert client.get(f"/cases/{other.id}").status_code == 200
    assert client.get(f"/cases/{incoming.id}").status_code == 404
    assert not client.get(f"/duplicates?case_id={incoming.id}").json()["items"]
    for route in ("/cases", "/cases/by-article", "/cases/by-journal"):
        assert client.get(route, params={"article_id": incoming.article_id}).json()["total"] == 0
    after = client.get("/dashboard").json()
    assert after["duplicates"]["case"] == before["duplicates"]["case"] - 2
    assert after["cases_excluded_duplicate"] == before["cases_excluded_duplicate"] + 1
    assert client.get(f"{path(residual)}/decisions").json()["total"] == 0
    assert client.get(f"{url}/decisions").json()["items"][0]["justification"] == "Synthetic review"
    db.expire_all()
    assert db.get(Case, incoming.id).status == "excluded_duplicate"
    assert db.get(Case, older.id).status == "approved"
    event = db.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "case.duplicate_excluded",
            AuditEvent.case_id == incoming.id,
        )
    )
    assert event.new_value["decision_id"] == result["id"]
    assert event.reason is None
    assert pause.available_at is not None
    assert resolve_obligations(db, pause)
    assert obligation.resolution == "endpoint_excluded"
    with pytest.raises(DBAPIError, match="append-only"), db.begin_nested():
        db.delete(db.get_one(DuplicateDecision, result["id"]))
        db.flush()


def test_dismissal_waits_for_last_relevant_pair(review):
    db, client = review
    origin, first, second = cases(db, "in_progress", "to_be_reviewed", "approved")
    one, two = pair(db, origin, first), pair(db, origin, second)
    db.commit()
    assert decision(client, path(one)).status_code == 200
    assert client.get(f"/cases/{origin.id}").status_code == 404
    assert client.get(f"/cases/{first.id}").status_code == 200
    assert decision(client, path(two)).status_code == 200
    db.expire_all()
    assert client.get(f"/cases/{origin.id}").json()["case"]["status"] == "in_progress"
    assert client.get(f"/cases/{second.id}").json()["case"]["status"] == "approved"


def test_changes_stale_review_and_late_evidence_preserves_decision(review):
    db, client = review
    first, second = cases(db, "approved", "approved")
    candidate = pair(db, first, second)
    db.commit()
    url = path(candidate)
    assert decision(client, url, "confirmed", first.id).status_code == 409
    version = client.get(url).json()["review_version"]

    def add_evidence():
        db.add(
            CaseDuplicateEvidence(
                candidate_id=candidate.id,
                fingerprint=uuid4().hex,
                origin_case_id=first.id,
                details={},
            )
        )
        db.commit()

    add_evidence()
    assert decision(client, url, version=version).json()["detail"]["code"] == "review_stale"
    assert decision(client, url).status_code == 200
    add_evidence()
    detail = client.get(url).json()
    assert detail["state"] == "dismissed"
    assert detail["has_new_evidence"]
    assert len(detail["evidence"]) == 2
    assert client.get("/duplicates/counts").json()["reviewed_with_new_evidence"] >= 1


def test_late_explanation_does_not_change_review_version(review):
    db, client = review
    first, second = cases(db, "to_be_reviewed", "approved")
    candidate = pair(db, first, second)
    evidence = CaseDuplicateEvidence(
        candidate_id=candidate.id,
        fingerprint=uuid4().hex,
        origin_case_id=first.id,
        details={},
    )
    db.add(evidence)
    db.flush()
    job = CaseDuplicateExplanation(evidence_id=evidence.id, prompt_version="synthetic-v1")
    db.add(job)
    db.commit()
    url = path(candidate)
    original = client.get(url).json()
    assert original["evidence"][0]["explanations"][0]["status"] == "disabled"
    job.outcome = "succeeded"
    job.explanation = "Synthetic explanation"
    job.completed_at = datetime.now(UTC)
    db.commit()
    updated = client.get(url).json()
    assert updated["evidence"][0]["explanations"][0]["status"] == "available"
    assert updated["review_version"] == original["review_version"]
    saved = decision(client, url, version=original["review_version"])
    assert saved.status_code == 200, saved.text
    assert saved.json()["manifest"]["presented_explanations"] == []


def test_typed_routes_filters_roles_and_json_origin(review):
    db, client = review
    first, second = cases(db, "to_be_reviewed", "in_progress")
    case = pair(db, first, second)
    substance_id = db.scalar(
        select(CaseSchema.id).where(CaseSchema.field_key == "active_substance")
    )
    db.add(CaseField(case_id=second.id, field_id=substance_id, ai_value="peer-only-synthetic-name"))
    db.add(
        DuplicateCandidate(
            id=case.id,
            article_low_id=first.article_id,
            article_high_id=second.article_id,
            origin_article_id=first.article_id,
            evidence={},
        )
    )
    db.commit()
    url = f"/duplicates/article/{case.id}"
    assert client.get(url).json()["level"] == "article"
    assert client.get(path(case)).json()["level"] == "case"
    assert client.get("/duplicates/article/9000000").status_code == 404
    rows = client.get("/duplicates", params={"case_id": first.id, "page_size": 1}).json()
    assert rows["total"] == 1
    assert rows["items"][0]["level"] == "case"
    assert client.get("/duplicates", params={"case_id": first.id, "page": 2}).json()["items"] == []
    peer_match = client.get("/duplicates", params={"q": "peer-only-synthetic-name"})
    assert peer_match.status_code == 200
    assert [(item["level"], item["id"]) for item in peer_match.json()["items"]] == [
        ("case", case.id)
    ]
    assert client.get("/duplicates", params={"q": "invalid\x00search"}).status_code == 422
    assert TestClient(app).get(url).status_code == 401
    assert decision(client, url, justification="   ").status_code == 422
    assert decision(client, url, justification="invalid\x00text").status_code == 422
    assert decision(client, url, headers={"Origin": "https://other.invalid"}).status_code == 403
    assert (
        client.post(
            "/auth/login",
            json={
                "role": "superadmin",
                "passphrase": "duplicate-test",
            },
        ).status_code
        == 200
    )
    result = decision(client, url, "confirmed", headers={"Origin": "http://testserver"})
    assert result.status_code == 200, result.text
    assert result.json()["actor_role"] == "superadmin"
    db.expire_all()
    assert db.get(Case, first.id).status == "to_be_reviewed"
    assert db.get(Case, second.id).status == "in_progress"


@pytest.mark.parametrize("operation", ["record_event", "wake_pauses"])
def test_failed_followup_rolls_back_exclusion(review, monkeypatch, operation):
    db, client = review
    origin, peer = cases(db, "to_be_reviewed", "approved")
    candidate = pair(db, origin, peer)
    db.commit()

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic transaction failure")

    monkeypatch.setattr(duplicate_decisions, operation, fail)
    with pytest.raises(RuntimeError, match="synthetic transaction failure"):
        decision(client, path(candidate), "confirmed", origin.id)
    db.expire_all()
    assert db.get(Case, origin.id).status == "to_be_reviewed"
    assert client.get(f"{path(candidate)}/decisions").json()["total"] == 0


def test_t23_migration_preserves_existing_pairs_and_guards_downgrade(engines):
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import text

    revision = import_module("migrations.versions.0014_duplicate_review")
    with engines[0].connect() as connection, connection.begin() as tx:
        with Operations.context(MigrationContext.configure(connection)):
            revision.downgrade()
            with Session(connection) as db:
                first, second = cases(db, "to_be_reviewed", "approved")
                candidate = pair(db, first, second)
                db.add(
                    CaseDuplicateEvidence(
                        candidate_id=candidate.id,
                        fingerprint=uuid4().hex,
                        origin_case_id=first.id,
                        details={"score": 0.9},
                    )
                )
                article_pair_id = db.scalar(
                    text(
                        "INSERT INTO duplicate_candidates "
                        "(article_low_id, article_high_id, origin_article_id, evidence) "
                        "VALUES (:a, :b, :a, '{}'::jsonb) RETURNING id"
                    ),
                    {"a": first.article_id, "b": second.article_id},
                )
                case_id = candidate.id
                db.commit()

            revision.upgrade()
            with Session(connection) as db:
                assert db.get_one(DuplicateCandidate, article_pair_id).created_at is None
                assert db.scalar(
                    select(CaseDuplicateEvidence).where(
                        CaseDuplicateEvidence.candidate_id == case_id,
                    )
                ).details == {"score": 0.9}
                from app.duplicate_detail import view

                article_pair = db.get_one(DuplicateCandidate, article_pair_id)
                detail = view(db, "article", article_pair)
                duplicate_decisions.decide(
                    db,
                    "article",
                    article_pair_id,
                    "user",
                    uuid4().hex,
                    duplicate_decisions.DecisionRequest(
                        outcome="dismissed",
                        justification="Migration test",
                        review_version=detail.review_version,
                    ),
                )
                db.commit()
            with pytest.raises(RuntimeError, match="refusing downgrade"):
                revision.downgrade()
        tx.rollback()


@pytest.mark.parametrize("same_pair,same_request", [(True, False), (False, False), (True, True)])
def test_concurrent_confirmations_cannot_exclude_each_others_reference(
    engines, same_pair, same_request
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from fastapi import HTTPException

    from app.duplicate_detail import view

    engine = engines[1]
    with Session(engine) as db:
        first, shared, peer = cases(db, "to_be_reviewed", "to_be_reviewed", "to_be_reviewed")
        one = pair(db, first, shared)
        two = one if same_pair else pair(db, shared, peer)
        attempts = [
            (one.id, first.id, view(db, "case", one).review_version),
            (two.id, first.id if same_request else shared.id, view(db, "case", two).review_version),
        ]
        db.commit()

    ready = Barrier(2, timeout=5)
    shared_key = uuid4().hex

    def confirm(attempt):
        candidate_id, excluded_id, version = attempt
        with Session(engine) as db:
            ready.wait()
            body = duplicate_decisions.DecisionRequest(
                outcome="confirmed",
                justification="Concurrent synthetic review",
                excluded_case_id=excluded_id,
                review_version=version,
            )
            try:
                result = duplicate_decisions.decide(
                    db,
                    "case",
                    candidate_id,
                    "user",
                    shared_key if same_request else uuid4().hex,
                    body,
                )
                db.commit()
            except HTTPException as error:
                return error.status_code, None
            return 200, result

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(confirm, attempts))
    assert sorted(status for status, _ in results) == [200, 200 if same_request else 409]
    if same_request:
        assert results[0][1] == results[1][1]
    saved = next(result for _, result in results if result)
    with Session(engine) as db:
        assert db.get(Case, saved.excluded_case_id).status == "excluded_duplicate"
        assert db.get(Case, saved.retained_case_id).status == "to_be_reviewed"
