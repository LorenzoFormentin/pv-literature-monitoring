"""Transactional admissions and content-free audit for technical support."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import Event, SupportAction, record_event
from app.auth import Role
from app.models import SupportTicket

ACTIVE_STATES = ("pending", "sending")


def admission_lock(db: Session) -> None:
    db.execute(select(func.pg_advisory_xact_lock(270018)))


def active_count(db: Session) -> int:
    return db.scalar(
        select(func.count())
        .select_from(SupportTicket)
        .where(SupportTicket.state.in_(ACTIVE_STATES))
    )


def audit_ticket(
    db: Session,
    ticket: SupportTicket,
    action: SupportAction,
    *,
    role: Role | None = None,
    recovery: str | None = None,
) -> None:
    details = {"state": ticket.state, "attempt": ticket.attempts}
    if ticket.diagnostic is not None:
        details["code"] = ticket.diagnostic
    if recovery is not None:
        details["origin"] = recovery
    record_event(
        db,
        Event(
            action=action,
            actor_type="system" if role is None else "user",
            actor_role=role,
            entity_id=str(ticket.id),
            new_value=details,
        ),
    )
