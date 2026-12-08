"""Durable inputs and committed eligibility observations for in-app notifications."""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, union
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session

from app.duplicate_rules import (
    OPEN_CASE_STATES,
    REVIEW_CYCLE,
    article_pending,
    case_pending,
    clinical_blocked,
)
from app.models import (
    AppSetting,
    AuditEvent,
    Case,
    CaseDuplicateCandidate,
    CaseReport,
    DuplicateCandidate,
    Notification,
    NotificationCaseState,
    NotificationDelivery,
    NotificationWork,
    SearchRun,
)

ACTIVATION = "notifications_activation_v1"
POLICY_VERSION = 1
BASELINE_BATCH = 100
MAX_ATTEMPTS = 3
BOTH_ROLES = ("user", "superadmin")
RECIPIENTS = {
    "case_available": BOTH_ROLES,
    "case_reopened": BOTH_ROLES,
    "duplicate_pending": BOTH_ROLES,
    "source_errors": BOTH_ROLES,
    "search_failed": ("superadmin",),
    "report_available": BOTH_ROLES,
    "report_failed": ("superadmin",),
}


def enqueue(db: Session, kind: str, entity_id: int, **details: Any) -> None:
    activation = db.get(AppSetting, ACTIVATION)
    if activation is not None and activation.value["active"]:
        db.add(NotificationWork(kind=kind, entity_id=entity_id, details=details))


def publish(db: Session, kind: str, key: str, occurred_at: datetime, **fields: Any) -> None:
    row = db.execute(
        insert(Notification)
        .values(kind=kind, key=key, occurred_at=occurred_at, version=POLICY_VERSION, **fields)
        .on_conflict_do_nothing(index_elements=[Notification.key])
        .returning(Notification.id, Notification.published_at)
    ).one_or_none()
    if row is not None:
        db.add_all(
            NotificationDelivery(notification_id=row.id, role=role, published_at=row.published_at)
            for role in RECIPIENTS[kind]
        )


def _case_observations():
    return select(Case.id, Case.status, clinical_blocked().label("blocked"), func.clock_timestamp())


def _observed_state(status: str, blocked: bool) -> str:
    if status in OPEN_CASE_STATES and blocked:
        return "blocked"
    return status


def baseline_batch(db: Session) -> bool:
    """Persist a silent baseline in batches. Run with all domain writers stopped."""
    db.execute(select(func.pg_advisory_xact_lock(2516, 0)))
    marker = db.get(AppSetting, ACTIVATION)
    if marker is not None and marker.value["active"]:
        return True
    cursor = marker.value["cursor"] if marker else 0
    rows = db.execute(
        _case_observations().where(Case.id > cursor).order_by(Case.id).limit(BASELINE_BATCH)
    ).all()
    for row in rows:
        case_id, status, blocked, observed_at = row
        db.add(
            NotificationCaseState(
                case_id=case_id, state=_observed_state(status, blocked), observed_at=observed_at
            )
        )
    done = len(rows) < BASELINE_BATCH
    progress = {"cursor": rows[-1].id if rows else cursor, "active": done}
    if marker is None:
        db.add(AppSetting(key=ACTIVATION, value=progress))
    else:
        marker.value = progress
    return done


def reconcile_case(db: Session, case_id: int) -> None:
    # Serialize observations before reading the projection. Domain writers never take this lock.
    db.execute(select(func.pg_advisory_xact_lock(-case_id)))
    current = db.execute(_case_observations().where(Case.id == case_id)).one_or_none()
    if current is None:
        return
    _, status, blocked, observed_at = current
    state = _observed_state(status, blocked)
    previous = db.get(NotificationCaseState, case_id)
    if previous is None:
        # A complete silent baseline precedes the activation of all producers.
        previous = NotificationCaseState(
            case_id=case_id,
            state=state,
            new_case=True,
            initial_sent=False,
            generation=0,
            observed_at=observed_at,
        )
        db.add(previous)
    if state == "to_be_reviewed" and previous.new_case and not previous.initial_sent:
        publish(db, "case_available", f"case_available:{case_id}", observed_at, case_id=case_id)
        previous.initial_sent = True
    elif previous.state == "blocked" and state in OPEN_CASE_STATES:
        previous.generation += 1
        publish(
            db,
            "case_reopened",
            f"case_reopened:{case_id}:{previous.generation}",
            observed_at,
            case_id=case_id,
        )
    previous.state = state
    previous.observed_at = observed_at


def repair_batch(db: Session) -> int:
    """Advance a persisted, indexed scan without inspecting more than one batch."""
    db.execute(select(func.pg_advisory_xact_lock(2516, 1)))
    marker = db.get(AppSetting, ACTIVATION)
    if marker is None or not marker.value["active"]:
        return 0
    cursor = marker.value.get("repair_cursor", 0)
    case_ids = db.scalars(
        select(Case.id).where(Case.id > cursor).order_by(Case.id).limit(BASELINE_BATCH)
    ).all()
    for case_id in case_ids:
        reconcile_case(db, case_id)
    marker.value = {
        **marker.value,
        "repair_cursor": case_ids[-1] if len(case_ids) == BASELINE_BATCH else 0,
    }
    return len(case_ids)


def _reconcile_related(db: Session, job: NotificationWork) -> bool:
    if job.kind == "reconcile_run":
        origins = select(AuditEvent.case_id).where(
            AuditEvent.search_run_id == job.entity_id, AuditEvent.action == "case.created"
        )
    else:
        origins = select(Case.id).where(Case.id == job.entity_id)
    pair = CaseDuplicateCandidate
    related = union(
        origins,
        select(pair.case_low_id).where(pair.case_high_id.in_(origins)),
        select(pair.case_high_id).where(pair.case_low_id.in_(origins)),
    ).subquery()
    case_ids = db.scalars(
        select(related.c[0])
        .where(related.c[0] > job.cursor)
        .order_by(related.c[0])
        .limit(BASELINE_BATCH)
    ).all()
    for case_id in case_ids:
        reconcile_case(db, case_id)
    if len(case_ids) == BASELINE_BATCH:
        job.cursor = case_ids[-1]
        return False
    return True


def _project_duplicate(db: Session, job: NotificationWork) -> None:
    if job.kind == "article_duplicate":
        model, pending, level = DuplicateCandidate, article_pending(), "article"
    else:
        model, pending, level = CaseDuplicateCandidate, case_pending(), "case"
    if db.scalar(select(model.id).where(model.id == job.entity_id, pending)) is not None:
        publish(
            db,
            "duplicate_pending",
            f"duplicate_pending:{level}:{job.entity_id}:{REVIEW_CYCLE}",
            job.created_at,
            details=job.details,
            **{f"{level}_candidate_id": job.entity_id},
        )


def _project_report(db: Session, job: NotificationWork) -> None:
    report = db.get(CaseReport, job.entity_id)
    expected = "available" if job.kind == "report_available" else "failed"
    if report is None or report.state != expected:
        return
    if (
        expected == "failed"
        and db.scalar(
            select(CaseReport.id)
            .where(CaseReport.case_id == report.case_id, CaseReport.version > report.version)
            .limit(1)
        )
        is not None
    ):
        return
    publish(
        db,
        job.kind,
        f"{job.kind}:{report.id}",
        report.generated_at or job.created_at,
        case_id=report.case_id,
        report_id=report.id,
        details=job.details,
    )


def _project_search(db: Session, job: NotificationWork) -> None:
    run = db.get_one(SearchRun, job.entity_id)
    if run.finished_at is None:
        return
    consulted = db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.search_run_id == run.id,
            AuditEvent.action == "source.consulted",
            AuditEvent.entity_id.in_([str(source_id) for source_id in run.source_ids]),
        )
        .ext(distinct_on(AuditEvent.entity_id))
        .order_by(AuditEvent.entity_id, AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
    ).all()
    failed = sum(event.new_value["outcome"] == "failed" for event in consulted)
    partial = sum(
        event.new_value["outcome"] == "ok" and event.new_value.get("error_count", 0) > 0
        for event in consulted
    )
    if failed or partial:
        publish(
            db,
            "source_errors",
            f"source_errors:{run.id}",
            run.finished_at,
            run_id=run.id,
            details={
                "failed": failed,
                "partial": partial,
                "unrecorded": len(run.source_ids) - len(consulted),
            },
        )
    reason = "interrupted" if run.outcome == "interrupted" else job.details["reason"]
    explained_by_sources = (
        reason == "source_access" and failed > 0 and failed == len(run.source_ids)
    )
    if run.outcome in ("failed", "interrupted") and not explained_by_sources:
        publish(
            db,
            "search_failed",
            f"search_failed:{run.id}",
            run.finished_at,
            run_id=run.id,
            details={"reason": reason},
        )


def _project(db: Session, job: NotificationWork) -> bool:
    match job.kind:
        case "reconcile_case":
            reconcile_case(db, job.entity_id)
        case "reconcile_peers" | "reconcile_run":
            return _reconcile_related(db, job)
        case "article_duplicate" | "case_duplicate":
            _project_duplicate(db, job)
        case "report_available" | "report_failed":
            _project_report(db, job)
        case "search_closed":
            _project_search(db, job)
        case "search_started":
            pass
        case _:
            raise ValueError("Unsupported notification work")
    return True


def consume_one(db: Session) -> bool:
    job = db.scalar(
        select(NotificationWork)
        .where(
            NotificationWork.completed_at.is_(None),
            NotificationWork.exhausted_at.is_(None),
            NotificationWork.available_at <= func.clock_timestamp(),
        )
        .order_by(NotificationWork.available_at, NotificationWork.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return False
    try:
        with db.begin_nested():
            if job.version != POLICY_VERSION:
                raise ValueError("Unsupported notification work")
            if _project(db, job):
                job.completed_at = func.clock_timestamp()
            job.diagnostic = None
    except Exception as error:
        job.attempts += 1
        job.diagnostic = type(error).__name__
        if job.attempts >= MAX_ATTEMPTS:
            job.exhausted_at = func.clock_timestamp()
        else:
            job.available_at = func.clock_timestamp() + timedelta(seconds=15 * 2**job.attempts)
    return True
