"""Reconcile a Mailpit capture or authorize one new bounded delivery sequence."""

import argparse
import re
from email.parser import BytesHeaderParser
from http.client import HTTPConnection, HTTPException
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.audit import SupportAction
from app.config import Settings
from app.db import get_session
from app.models import SupportTicket
from app.support_queue import active_count, admission_lock, audit_ticket
from app.support_smtp import MAILPIT_IP


def captured_message_id(capture: str) -> str | None:
    # Mailpit capture IDs are distinct from the stable SMTP Message-ID.
    if not re.fullmatch(r"[a-zA-Z0-9-]{1,100}", capture):
        return None
    connection = HTTPConnection(MAILPIT_IP, 8025, timeout=3)
    try:
        connection.request("GET", f"/api/v1/message/{capture}/raw")
        with connection.getresponse() as reply:
            if reply.status != 200:
                return None
            return BytesHeaderParser().parsebytes(reply.read(8192)).get("Message-ID")
    except (OSError, HTTPException):
        return None
    finally:
        connection.close()


def recover(ticket_id: UUID, capture: str | None, settings: Settings) -> bool:
    evidence = captured_message_id(capture) if capture else None
    with get_session() as db:
        admission_lock(db)
        row = db.scalar(
            select(SupportTicket).where(SupportTicket.id == ticket_id).with_for_update()
        )
        if row is None or row.state not in {"failed", "uncertain", "sending"}:
            return False
        now = db.scalar(select(func.clock_timestamp()))
        if row.lease_until is not None and row.lease_until > now:
            return False
        if capture:
            if evidence != row.message_id:
                return False
            row.state = "smtp_accepted"
            row.smtp_accepted_at = now
            row.diagnostic = "capture_verified"
            origin = "mailpit_capture"
        else:
            # An expired sending claim already occupies one active slot.
            current = active_count(db) - int(row.state == "sending")
            if not settings.support_mail_configured or current >= settings.support_queue_limit:
                return False
            row.state = "pending"
            row.attempts = 0
            row.next_attempt_at = now
            row.diagnostic = "resend_authorized"
            origin = "operator_cli"
        row.attempt_token = row.lease_until = None
        row.updated_at = now
        audit_ticket(db, row, SupportAction.RECOVERED, recovery=origin)
        if capture:
            audit_ticket(db, row, SupportAction.SMTP_ACCEPTED)
        db.commit()
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticket_id", type=UUID)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--capture", help="Mailpit capture ID")
    operation.add_argument("--resend-accept-duplicate-risk", action="store_true")
    parser.add_argument(
        "--worker-stopped",
        required=True,
        action="store_true",
        help="Attest all support workers and SMTP children have stopped",
    )
    args = parser.parse_args()
    try:
        success = recover(args.ticket_id, args.capture, Settings())
    except SQLAlchemyError:
        success = False
    print("Support ticket recovery recorded." if success else "Support ticket recovery refused.")
    return 0 if success else 2


if __name__ == "__main__":
    raise SystemExit(main())
