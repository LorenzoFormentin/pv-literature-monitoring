"""Life cycle of a search run. Every function works in the caller's transaction and writes the
audit event together with the change."""

from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import Event, record_event
from app.models import AppSetting, SearchRun

STALE_AFTER = timedelta(hours=1)
FREQUENCY_KEY = "search_frequency_days"
DEFAULT_FREQUENCY_DAYS = 7

Outcome = Literal["succeeded", "failed"]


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
) -> None:
    run.finished_at = datetime.now(UTC)
    run.outcome = outcome
    run.counts = counts
    record_event(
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


def expire_stale_runs(db: Session) -> None:
    """A run left open (worker killed, job lost) would block every later one."""
    stale = db.scalars(
        select(SearchRun)
        .where(SearchRun.finished_at.is_(None))
        .where(SearchRun.started_at < datetime.now(UTC) - STALE_AFTER)
        .with_for_update(key_share=True)
    ).all()
    for run in stale:
        close_run(db, run, "failed", reason="No result within one hour")


def scheduled_run_due(db: Session) -> bool:
    """True if the configured interval has passed since the last scheduled run that did not fail."""
    setting = db.get(AppSetting, FREQUENCY_KEY)
    days = setting.value if setting else DEFAULT_FREQUENCY_DAYS
    if type(days) is not int or days < 1:
        raise ValueError(f"app_settings.{FREQUENCY_KEY} must be a positive integer, got {days!r}")
    recent = db.scalar(
        select(SearchRun.id)
        .where(SearchRun.trigger == "scheduled")
        .where(SearchRun.outcome.is_distinct_from("failed"))
        .where(SearchRun.started_at > datetime.now(UTC) - timedelta(days=days))
        .limit(1)
    )
    return recent is None
