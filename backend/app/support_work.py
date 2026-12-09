"""Claim and finalize a single support delivery per worker invocation."""

from datetime import timedelta
from email.message import EmailMessage
from email.policy import SMTP
from random import uniform
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import SupportAction
from app.config import Settings
from app.db import get_session
from app.models import SupportTicket
from app.support_queue import audit_ticket
from app.support_smtp import RECIPIENT, RETRYABLE, SENDER, UNCERTAIN, Outcome, send_bounded


def message_bytes(ticket: SupportTicket) -> bytes:
    message = EmailMessage(policy=SMTP)
    message["From"] = SENDER
    message["To"] = RECIPIENT
    message["Message-ID"] = ticket.message_id
    message["Subject"] = f"Technical support request {ticket.id}"
    message.set_content(
        f"Subject: {ticket.subject}\nPage: {ticket.page}\n\n{ticket.description}",
        cte="quoted-printable",
    )
    return message.as_bytes()


def claim(db: Session) -> tuple[UUID, UUID, bytes] | None:
    now = db.scalar(select(func.clock_timestamp()))
    stale = db.scalar(
        select(SupportTicket)
        .where(
            SupportTicket.state == "sending",
            SupportTicket.lease_until <= now,
        )
        .order_by(SupportTicket.lease_until)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if stale is not None:
        stale.state = "uncertain"
        stale.lease_until = stale.attempt_token = None
        stale.updated_at = now
        stale.diagnostic = Outcome.LEASE_EXPIRED.value
        audit_ticket(db, stale, SupportAction.SEND_UNCERTAIN)
    row = db.scalar(
        select(SupportTicket)
        .where(
            SupportTicket.state == "pending",
            SupportTicket.next_attempt_at <= now,
        )
        .order_by(SupportTicket.next_attempt_at, SupportTicket.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if row is None:
        return None
    token = uuid4()
    row.state = "sending"
    row.attempts += 1
    row.attempt_token = token
    row.lease_until = now + timedelta(seconds=30)
    row.updated_at = now
    row.diagnostic = None
    audit_ticket(db, row, SupportAction.SEND_ATTEMPTED)
    return row.id, token, message_bytes(row)


def finalize(db: Session, ticket_id: UUID, token: UUID, outcome: Outcome) -> bool:
    row = db.scalar(
        select(SupportTicket)
        .where(
            SupportTicket.id == ticket_id,
            SupportTicket.state == "sending",
            SupportTicket.attempt_token == token,
            SupportTicket.lease_until > func.clock_timestamp(),
        )
        .with_for_update()
    )
    if row is None:
        return False
    now = db.scalar(select(func.clock_timestamp()))
    row.updated_at = now
    row.lease_until = row.attempt_token = None
    row.diagnostic = outcome.value
    if outcome is Outcome.ACCEPTED:
        row.state = "smtp_accepted"
        row.smtp_accepted_at = now
        action = SupportAction.SMTP_ACCEPTED
    elif outcome in UNCERTAIN:
        row.state = "uncertain"
        action = SupportAction.SEND_UNCERTAIN
    else:
        action = SupportAction.SEND_FAILED
        if outcome in RETRYABLE and row.attempts < 3:
            row.state = "pending"
            row.next_attempt_at = now + timedelta(
                seconds=15 * 2 ** (row.attempts - 1) + uniform(0, 5)
            )
        else:
            row.state = "failed"
    audit_ticket(db, row, action)
    return True


def poll(settings: Settings) -> None:
    if not settings.support_mail_configured:
        return
    with get_session() as db:
        work = claim(db)
        db.commit()
    if work is not None:
        ticket_id, token, message = work
        outcome = send_bounded(message)
        with get_session() as db:
            finalize(db, ticket_id, token, outcome)
            db.commit()
