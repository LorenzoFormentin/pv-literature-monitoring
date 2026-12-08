"""Verify publication from committable T25 work against PostgreSQL."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_duplicate_review import cases, pair

from agent.article_dedup import save_candidate
from app import case_reports, duplicate_decisions, notification_work, search_runs
from app.audit import Event, record_event
from app.duplicate_detail import view
from app.models import (
    AppSetting,
    CaseReport,
    CaseRevision,
    ClinicalDecision,
    DuplicateCandidate,
    Notification,
    NotificationDelivery,
)


@pytest.fixture
def notification_db(engines):
    with engines[1].connect() as connection, connection.begin() as tx:
        with Session(connection, join_transaction_mode="create_savepoint") as db:
            if db.get(AppSetting, notification_work.ACTIVATION) is None:
                while not notification_work.baseline_batch(db):
                    db.flush()
            yield db
        tx.rollback()


def consume(db):
    while notification_work.consume_one(db):
        db.flush()


def test_new_case_only_published_when_first_available(notification_db):
    db = notification_db
    target, peer = cases(db, "to_be_reviewed", "to_be_reviewed")
    pair(db, target, peer)
    notification_work.enqueue(db, "reconcile_case", target.id)
    consume(db)
    query = select(Notification.kind).where(Notification.case_id == target.id)
    assert db.scalars(query).all() == []
    peer.status = "excluded_rejected"
    peer.rejection_reason = "Synthetic rejection"
    notification_work.enqueue(db, "reconcile_peers", peer.id)
    consume(db)
    assert db.scalars(query).all() == ["case_available"]
    next_peer = cases(db, "to_be_reviewed")[0]
    pair(db, target, next_peer)
    notification_work.enqueue(db, "reconcile_case", target.id)
    consume(db)
    next_peer.status = "excluded_duplicate"
    notification_work.enqueue(db, "reconcile_peers", next_peer.id)
    consume(db)
    assert set(db.scalars(query)) == {"case_available", "case_reopened"}


@pytest.mark.parametrize(
    "outcomes,run_outcome,reason,expected",
    [
        ([("failed", 0), ("ok", 2)], "succeeded", "other", {"source_errors"}),
        ([("failed", 0)], "failed", "source_access", {"source_errors"}),
        ([("failed", 0), None], "failed", "source_access", {"source_errors", "search_failed"}),
        ([("ok", 2), None], "interrupted", "other", {"source_errors", "search_failed"}),
        ([], "failed", "no_products", {"search_failed"}),
        ([], "succeeded", "other", set()),
    ],
)
def test_search_summary_uses_recorded_consultations(
    notification_db, outcomes, run_outcome, reason, expected
):
    db = notification_db
    run = search_runs.create_run(db, "manual", "superadmin")
    run.source_ids = list(range(1, len(outcomes) + 1))
    for source_id, result in zip(run.source_ids, outcomes, strict=True):
        if result is None:
            continue
        outcome, count = result
        record_event(
            db,
            Event(
                action="source.consulted",
                actor_type="agent",
                entity_id=str(source_id),
                search_run_id=run.id,
                reason="Synthetic consultation",
                new_value={"outcome": outcome, "error_count": count, "errors": ["not copied"]},
            ),
        )
    search_runs.close_run(db, run, run_outcome, notification_reason=reason)
    consume(db)
    items = {
        item.kind: item
        for item in db.scalars(select(Notification).where(Notification.run_id == run.id))
    }
    assert items.keys() == expected
    if "source_errors" in items:
        assert items["source_errors"].details == {
            "failed": outcomes.count(("failed", 0)),
            "partial": outcomes.count(("ok", 2)),
            "unrecorded": outcomes.count(None),
        }


def test_report_attempts_terminal_state_and_replacement(notification_db):
    db = notification_db
    case = cases(db, "approved")[0]
    db.add(
        CaseRevision(
            case_id=case.id, version=1, schema_version="test", snapshot={}, actor_role="user"
        )
    )
    db.flush()
    db.add(
        ClinicalDecision(
            case_id=case.id,
            version=1,
            outcome="approved",
            previous_status="to_be_reviewed",
            actor_role="user",
            reason="Synthetic approval",
            key="test",
            request_hash="test",
            facts={},
        )
    )
    db.flush()
    report = CaseReport(case_id=case.id, template_version="test", template_digest="test")
    db.add(report)
    db.flush()
    report_query = select(Notification).where(Notification.case_id == case.id)
    for attempts in (1, 2):
        report.attempts = attempts
        case_reports._record_attempt(db, report)
    consume(db)
    assert db.scalars(report_query).all() == []
    report.state = "failed"
    report.attempts = 3
    case_reports._record_attempt(db, report)
    consume(db)
    failed = db.scalars(report_query).one()
    assert failed.kind == "report_failed"
    assert db.scalars(
        select(NotificationDelivery.role).where(NotificationDelivery.notification_id == failed.id)
    ).all() == ["superadmin"]
    replacement = CaseReport(
        case_id=case.id,
        version=2,
        template_version="test",
        template_digest="test",
        state="available",
        generated_at=func.clock_timestamp(),
    )
    db.add(replacement)
    db.flush()
    case_reports._record_attempt(db, replacement)
    consume(db)
    assert {item.kind for item in db.scalars(report_query)} == {"report_failed", "report_available"}


def test_article_pair_creation_and_new_evidence_have_one_delivery(notification_db):
    db = notification_db
    left, right = cases(db, "to_be_reviewed", "to_be_reviewed")
    assert save_candidate(db, left.article_id, right.article_id, None, {"doi": {"match": True}})
    assert not save_candidate(db, right.article_id, left.article_id, None, {"doi": {"match": True}})
    assert save_candidate(db, right.article_id, left.article_id, None, {"title": {"match": True}})
    consume(db)
    candidate_id = db.scalar(
        select(DuplicateCandidate.id).where(DuplicateCandidate.article_low_id == left.article_id)
    )
    notices = db.scalars(
        select(Notification).where(Notification.article_candidate_id == candidate_id)
    ).all()
    assert len(notices) == 1
    assert notices[0].key == f"duplicate_pending:article:{candidate_id}:1"


def test_pair_decided_before_projection_is_not_delivered(notification_db):
    db = notification_db
    left, right = cases(db, "to_be_reviewed", "to_be_reviewed")
    candidate = pair(db, left, right)
    notification_work.enqueue(db, "case_duplicate", candidate.id)
    duplicate_decisions.decide(
        db,
        "case",
        candidate.id,
        "user",
        "synthetic-pair-replay",
        duplicate_decisions.DecisionRequest(
            outcome="dismissed",
            justification="Synthetic review",
            review_version=view(db, "case", candidate).review_version,
        ),
    )
    consume(db)
    assert (
        db.scalar(select(Notification.id).where(Notification.case_candidate_id == candidate.id))
        is None
    )
