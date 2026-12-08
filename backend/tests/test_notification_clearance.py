"""Reproduce the indirect T23 clearance omission before projecting notifications."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_duplicate_review import cases, pair

from app import duplicate_decisions, notification_work
from app.duplicate_detail import view
from app.duplicate_rules import clinical_visible
from app.models import (
    AppSetting,
    AuditEvent,
    Case,
    Notification,
    NotificationCaseState,
    NotificationDelivery,
    NotificationWork,
)


@pytest.mark.parametrize("first_commit", [0, 1])
@pytest.mark.parametrize("rollback_second", [False, True])
@pytest.mark.parametrize("poll_between_commits", [False, True])
def test_indirect_decisions_can_omit_clearance(
    engines, monkeypatch, first_commit, rollback_second, poll_between_commits
):
    engine = engines[1]
    with Session(engine) as db:
        target, left, right, retained_left, retained_right = cases(db, *["to_be_reviewed"] * 5)
        pair(db, target, left)
        pair(db, target, right)
        target_id = target.id
        attempts = []
        for excluded, retained in ((left, retained_left), (right, retained_right)):
            candidate = pair(db, excluded, retained)
            attempts.append(
                (
                    candidate.id,
                    duplicate_decisions.DecisionRequest(
                        outcome="confirmed",
                        justification="Independent synthetic review",
                        excluded_case_id=excluded.id,
                        review_version=view(db, "case", candidate).review_version,
                    ),
                )
            )
        activation = db.get(AppSetting, notification_work.ACTIVATION)
        if activation is None:
            while not notification_work.baseline_batch(db):
                db.flush()
        else:
            notification_work.reconcile_case(db, target_id)
            db.flush()
            db.get_one(NotificationCaseState, target_id).new_case = False
        db.commit()

    both_clearance_checks_finished = Barrier(2, timeout=15)
    first_committed = Event()
    release_second = Event()
    wake_pauses = duplicate_decisions.wake_pauses

    def wait_after_clearance_check(db, decision, excluded_case_id):
        both_clearance_checks_finished.wait()
        wake_pauses(db, decision, excluded_case_id)

    monkeypatch.setattr(duplicate_decisions, "wake_pauses", wait_after_clearance_check)

    def confirm(index):
        candidate_id, body = attempts[index]
        with Session(engine) as db:
            duplicate_decisions.decide(db, "case", candidate_id, "user", uuid4().hex, body)
            if index == first_commit:
                db.commit()
                first_committed.set()
            else:
                assert release_second.wait(15)
                if rollback_second:
                    db.rollback()
                else:
                    db.commit()

    visible = select(Case.id).where(Case.id == target_id, clinical_visible())
    notifications = select(Notification.id).where(Notification.case_id == target_id)

    def consume_pending():
        with Session(engine) as db:
            while notification_work.consume_one(db):
                db.commit()

    with ThreadPoolExecutor(max_workers=2) as executor:
        pending = [executor.submit(confirm, index) for index in range(2)]
        try:
            assert first_committed.wait(15)
            with Session(engine) as db:
                assert db.scalar(visible) is None
            if poll_between_commits:
                consume_pending()
            with Session(engine) as db:
                assert db.scalar(notifications) is None
        finally:
            release_second.set()
        for result in pending:
            result.result(timeout=15)

    with ThreadPoolExecutor(max_workers=2) as executor:
        consumers = [executor.submit(consume_pending) for _ in range(2)]
        for result in consumers:
            result.result(timeout=15)

    with Session(engine) as db:
        notification_work.enqueue(db, "reconcile_case", target_id)
        db.commit()
        assert notification_work.consume_one(db)
        db.rollback()
    consume_pending()

    with Session(engine) as db:
        assert db.scalar(visible) == (None if rollback_second else target_id)
        assert (
            db.scalar(
                select(AuditEvent.id).where(
                    AuditEvent.case_id == target_id,
                    AuditEvent.action == "case.duplicate_review_cleared",
                )
            )
            is None
        )
        emitted = db.scalars(notifications).all()
        if rollback_second:
            assert emitted == []
        else:
            assert len(emitted) == 1
            assert db.get(Notification, emitted[0]).kind == "case_reopened"
            assert set(
                db.scalars(
                    select(NotificationDelivery.role).where(
                        NotificationDelivery.notification_id == emitted[0]
                    )
                )
            ) == {"user", "superadmin"}


def test_silent_baseline_resumes_after_rollback(engines, monkeypatch):
    with (
        engines[1].connect() as connection,
        connection.begin(),
        Session(connection, join_transaction_mode="create_savepoint") as db,
    ):
        cursor = db.scalar(select(func.coalesce(func.max(Case.id), 0)))
        marker = db.get(AppSetting, notification_work.ACTIVATION)
        if marker is None:
            db.add(AppSetting(key=notification_work.ACTIVATION, value={}))
            db.flush()
            marker = db.get_one(AppSetting, notification_work.ACTIVATION)
        marker.value = {"cursor": cursor, "active": False}
        first, second = cases(db, "to_be_reviewed", "in_progress")
        first_id, second_id = first.id, second.id
        monkeypatch.setattr(notification_work, "BASELINE_BATCH", 1)
        db.flush()

        with pytest.raises(RuntimeError, match="interrupted"), db.begin_nested():
            assert not notification_work.baseline_batch(db)
            db.flush()
            raise RuntimeError("interrupted")
        assert db.get(NotificationCaseState, first_id) is None
        assert not notification_work.baseline_batch(db)
        db.commit()
        assert not notification_work.baseline_batch(db)
        db.commit()
        assert notification_work.baseline_batch(db)
        db.commit()
        assert notification_work.baseline_batch(db)
        states = [db.get_one(NotificationCaseState, item) for item in (first_id, second_id)]
        assert [(state.state, state.new_case) for state in states] == [
            ("to_be_reviewed", False),
            ("in_progress", False),
        ]
        assert db.scalars(select(Notification.id).where(Notification.case_id > cursor)).all() == []
        connection.rollback()


def test_committed_signal_survives_older_observation(engines, monkeypatch):
    engine = engines[1]
    with Session(engine) as db:
        target, peer = cases(db, "to_be_reviewed", "to_be_reviewed")
        candidate = pair(db, target, peer)
        target_id = target.id
        candidate_id = candidate.id
        marker = db.get(AppSetting, notification_work.ACTIVATION)
        if marker is None:
            while not notification_work.baseline_batch(db):
                db.flush()
        else:
            notification_work.reconcile_case(db, target_id)
        notification_work.enqueue(db, "reconcile_case", target_id)
        db.commit()

    snapshot_taken = Event()
    release = Event()
    observed_state = notification_work._observed_state

    def pause_observation(status, blocked):
        snapshot_taken.set()
        assert release.wait(15)
        return observed_state(status, blocked)

    def consume():
        with Session(engine) as db:
            assert notification_work.consume_one(db)
            db.commit()

    monkeypatch.setattr(notification_work, "_observed_state", pause_observation)
    with ThreadPoolExecutor(max_workers=1) as executor:
        old = executor.submit(consume)
        try:
            assert snapshot_taken.wait(15)
            with Session(engine) as db:
                candidate = db.get_one(type(candidate), candidate_id)
                duplicate_decisions.decide(
                    db,
                    "case",
                    candidate_id,
                    "user",
                    uuid4().hex,
                    duplicate_decisions.DecisionRequest(
                        outcome="dismissed",
                        justification="Independent synthetic review",
                        review_version=view(db, "case", candidate).review_version,
                    ),
                )
                db.commit()
        finally:
            release.set()
        old.result(timeout=15)
    with Session(engine) as db:
        assert (
            db.scalar(
                select(NotificationWork.id).where(
                    NotificationWork.entity_id == target_id, NotificationWork.completed_at.is_(None)
                )
            )
            is not None
        )
        while notification_work.consume_one(db):
            db.commit()
        assert db.get_one(NotificationCaseState, target_id).state == "to_be_reviewed"
        assert (
            len(db.scalars(select(Notification.id).where(Notification.case_id == target_id)).all())
            == 1
        )
