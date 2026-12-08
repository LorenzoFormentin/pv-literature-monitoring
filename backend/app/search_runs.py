"""Life cycle of a search run. Every function works in the caller's transaction and writes the
audit event together with the change."""

from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import Event, record_event
from app.models import AppSetting, AuditEvent, NotificationWork, SearchRun
from app.notification_work import enqueue as enqueue_notification

# Time without any audit event of the run. One article can keep the OCR busy for up to six hours
# (ADR 0013); a worker that restarts closes its runs at once (close_interrupted_runs).
STALE_AFTER = timedelta(hours=7)
FREQUENCY_KEY = "search_frequency_days"
DEFAULT_FREQUENCY_DAYS = 7

Outcome = Literal["succeeded", "failed", "interrupted"]


class RunAlreadyActive(Exception):
    pass


def create_run(db: Session, trigger: Literal["manual", "scheduled"], role: str | None) -> SearchRun:
    """role is the operator's role for a manual run, None for a scheduled one."""
    expire_stale_runs(db)
    run = SearchRun(trigger=trigger, requested_by=role)
    try:
        with db.begin_nested():
            db.add(run)
    except IntegrityError as error:
        if "uq_search_runs_open" not in str(error.orig):
            raise
        raise RunAlreadyActive from None
    record_event(
        db,
        Event(
            actor_type="user" if role else "system",
            actor_role=role,
            action="search_run.started",
            entity_id=str(run.id),
            search_run_id=run.id,
            new_value={"trigger": trigger},
        ),
    )
    enqueue_notification(db, "search_started", run.id)
    return run


def open_run(db: Session, run_id: int) -> SearchRun | None:
    """The run, locked, if it is still in progress."""
    # key_share: FOR NO KEY UPDATE. A plain FOR UPDATE would block every other session that inserts
    # a row referencing this run (articles, audit events).
    run = db.get(SearchRun, run_id, with_for_update={"key_share": True}, populate_existing=True)
    return run if run and run.finished_at is None else None


def close_run(
    db: Session,
    run: SearchRun,
    outcome: Outcome,
    counts: dict[str, int] | None = None,
    reason: str | None = None,
    notification_reason: str = "other",
) -> None:
    run.finished_at = datetime.now(UTC)
    run.outcome = outcome
    run.counts = counts
    event = record_event(
        db,
        Event(
            actor_type="system",
            action="search_run.completed",
            entity_id=str(run.id),
            search_run_id=run.id,
            new_value={"outcome": outcome, "counts": counts},
            reason=reason,
        ),
    )
    enqueue_notification(db, "reconcile_run", run.id)
    started = db.scalar(
        select(NotificationWork.id)
        .where(
            NotificationWork.kind == "search_started",
            NotificationWork.entity_id == run.id,
        )
        .limit(1)
    )
    if started is not None:
        enqueue_notification(
            db, "search_closed", run.id, reason=notification_reason, audit_event_id=event.id
        )


def _open_runs(db: Session, *conditions) -> list[SearchRun]:
    query = select(SearchRun).where(SearchRun.finished_at.is_(None), *conditions)
    return list(db.scalars(query.with_for_update(key_share=True)))


def expire_stale_runs(db: Session) -> None:
    """A run left open without any progress (job lost, worker stuck) would block every later one."""
    last_event = (
        select(func.max(AuditEvent.occurred_at))
        .where(AuditEvent.search_run_id == SearchRun.id)
        .scalar_subquery()
    )
    # greatest() ignores NULL: a run without events counts from its start.
    last_progress = func.greatest(SearchRun.started_at, last_event)
    for run in _open_runs(db, last_progress < datetime.now(UTC) - STALE_AFTER):
        hours = int(STALE_AFTER.total_seconds() // 3600)
        close_run(db, run, "failed", reason=f"No progress for {hours} hours")


def close_interrupted_runs(db: Session) -> None:
    """For the start of the only worker (ADR 0006): nothing can be working on an open run."""
    for run in _open_runs(db):
        close_run(db, run, "interrupted", reason="The worker restarted before the search ended")


def scheduled_run_due(db: Session) -> bool:
    """True if the configured interval has passed since the last scheduled run that did not fail
    and was not interrupted."""
    setting = db.get(AppSetting, FREQUENCY_KEY)
    days = setting.value if setting else DEFAULT_FREQUENCY_DAYS
    if type(days) is not int or days < 1:
        raise ValueError(f"app_settings.{FREQUENCY_KEY} must be a positive integer, got {days!r}")
    recent = db.scalar(
        select(SearchRun.id)
        .where(SearchRun.trigger == "scheduled")
        # No outcome yet: still running.
        .where(or_(SearchRun.outcome.is_(None), SearchRun.outcome == "succeeded"))
        .where(SearchRun.started_at > datetime.now(UTC) - timedelta(days=days))
        .limit(1)
    )
    return recent is None
