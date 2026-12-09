"""Support validation, transaction, and SMTP boundary regressions."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from email import policy
from email.parser import BytesParser
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import support_routes, support_smtp
from app.auth import SessionInfo
from app.config import Settings
from app.main import app
from app.models import AuditEvent, SupportTicket
from app.support_routes import SupportRequest, submit
from app.support_smtp import Outcome
from app.support_work import claim, finalize


def configuration(**kwargs) -> Settings:
    return Settings(
        db_name="synthetic",
        db_user="synthetic",
        db_password="synthetic",
        support_enabled=True,
        support_smtp_host="mailpit",
        support_smtp_sender="literature-monitoring@example.invalid",
        support_smtp_recipient="support@example.invalid",
        **kwargs,
    )


def body(subject="Synthetic T27 subject"):
    return SupportRequest(subject=subject, page="Adverse events", description="Synthetic details")


@pytest.mark.parametrize(
    "subject", ["", "  ", "x" * 121, "Subject\r\nBcc: other", "x\x00", "x\u2028"]
)
def test_invalid_subject(subject):
    with pytest.raises(ValidationError):
        body(subject)


def test_normalization_and_extra_fields():
    value = SupportRequest(subject="  Synthetic  ", page="Other", description="  line\r\nline ")
    assert (value.subject, value.description) == ("Synthetic", "line\nline")
    with pytest.raises(ValidationError):
        SupportRequest.model_validate(value.model_dump() | {"recipient": "example.invalid"})


def test_api_responses_minimize_rejected_input_and_limit_stream(monkeypatch):
    monkeypatch.setattr(support_routes, "require_user", lambda _: SessionInfo(role="user"))
    monkeypatch.setattr(support_routes, "Settings", configuration)
    client = TestClient(app)
    headers = {"Idempotency-Key": str(uuid4()), "Content-Type": "application/json"}
    for content, extra, status in [
        (b'{"subject":"T27-secret","description":"details","page":"Settings"}', {}, 422),
        (b'{"sender":"T27-secret"}', {}, 422),
        (iter([b"A" * 8192, b"B" * 8192, b"C"]), {}, 413),
        (b"{}", {"Origin": "https://external.example.invalid"}, 403),
        (b"{}", {"X-Support-Role": "superadmin"}, 403),
        (b"{}", {"Content-Type": "text/plain"}, 415),
    ]:
        response = client.post("/support-tickets", headers=headers | extra, content=content)
        assert response.status_code == status
        assert response.headers["Cache-Control"] == "private, no-store"
        assert "T27-secret" not in response.text


def test_support_acquisition_and_delivery(support_engines):
    _, engine = support_engines
    settings = configuration(support_rate_per_role=1, support_queue_limit=1)
    key = uuid4()

    def create(role="user", request_key=key, subject="Synthetic T27 subject"):
        with Session(engine) as db:
            return submit(db, settings, role, request_key, body(subject))

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, replay = list(pool.map(lambda _: create(), range(2)))
    assert first == replay
    with pytest.raises(HTTPException) as conflict:
        create(subject="Another synthetic subject")
    assert conflict.value.status_code == 409
    with pytest.raises(HTTPException) as rate:
        create(request_key=uuid4())
    assert rate.value.detail["code"] == "support_rate_limit"
    with pytest.raises(HTTPException) as capacity:
        create(role="superadmin", request_key=uuid4())
    assert capacity.value.detail["code"] == "support_queue_full"

    with Session(engine) as db:
        work = claim(db)
        assert work is not None
        ticket_id, token, message = work
        db.commit()
    assert ticket_id == first.ticket_id
    smtp_message = BytesParser(policy=policy.default).parsebytes(message)
    assert smtp_message["To"] == support_smtp.RECIPIENT
    assert smtp_message["From"] == support_smtp.SENDER
    assert "Synthetic T27 subject" in smtp_message.get_body().get_content()

    with Session(engine) as db:
        assert not finalize(db, ticket_id, uuid4(), Outcome.ACCEPTED)
        assert finalize(db, ticket_id, token, Outcome.FINAL_REPLY_LOST)
        db.commit()
    with Session(engine) as db:
        assert claim(db) is None
        assert db.get(SupportTicket, ticket_id).state == "uncertain"
        events = db.scalars(select(AuditEvent).where(AuditEvent.entity_id == str(ticket_id))).all()
        assert {event.action for event in events} == {
            "support_ticket.created",
            "support_ticket.send_attempted",
            "support_ticket.send_uncertain",
        }
        assert "Synthetic" not in str([event.new_value for event in events])
    assert create() == first

    with Session(engine) as db:
        row = db.get(SupportTicket, ticket_id)
        expired = db.scalar(select(func.clock_timestamp())) - timedelta(seconds=1)
        row.state = "sending"
        row.attempt_token = token
        row.lease_until = expired
        db.commit()
    with Session(engine) as db:
        assert claim(db) is None
        assert db.get(SupportTicket, ticket_id).diagnostic == "lease_expired"
        assert not finalize(db, ticket_id, token, Outcome.ACCEPTED)
        db.commit()


@pytest.mark.parametrize(
    "failure, outcome",
    [
        (TimeoutError(), Outcome.DATA_INTERRUPTED),
        (support_smtp.smtplib.SMTPDataError(450, b"private response"), Outcome.TEMPORARY),
        (support_smtp.smtplib.SMTPDataError(550, b"private response"), Outcome.PERMANENT),
    ],
)
def test_smtp_data_failures(monkeypatch, failure, outcome):
    class Fake:
        write_finished = False

        def __init__(self, **kwargs):
            pass

        def connect(self, *args):
            return 220, b"synthetic"

        def ehlo_or_helo_if_needed(self):
            pass

        def mail(self, address):
            assert address == support_smtp.SENDER
            return 250, b"synthetic"

        def rcpt(self, address):
            assert address == support_smtp.RECIPIENT
            return 250, b"synthetic"

        def data(self, message):
            raise failure

        def close(self):
            pass

    monkeypatch.setattr(support_smtp, "MailpitSMTP", Fake)
    assert support_smtp.deliver(b"Synthetic message") == outcome


def test_migration_downgrade_protects_acquired_tickets(support_engines):
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect, text

    migration = import_module("migrations.versions.0018_support_tickets")
    owner, _ = support_engines
    with owner.connect() as conn, conn.begin() as transaction:
        with Operations.context(MigrationContext.configure(conn)):
            conn.execute(text("TRUNCATE support_tickets"))
            migration.downgrade()
            assert not inspect(conn).has_table("support_tickets")
            migration.upgrade()
            assert inspect(conn).has_table("support_tickets")
            with Session(bind=conn, join_transaction_mode="create_savepoint") as db:
                submit(db, configuration(), "user", uuid4(), body())
            with pytest.raises(RuntimeError, match="contains acquired requests"):
                migration.downgrade()
            assert inspect(conn).has_table("support_tickets")
        transaction.rollback()


def test_audit_failure_rolls_back_acquisition(support_engines, monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError

    _, engine = support_engines
    key = uuid4()

    def audit_failure(*args, **kwargs):
        raise SQLAlchemyError("synthetic transaction failure")

    with Session(engine) as db:
        with monkeypatch.context() as fault:
            fault.setattr(support_routes, "audit_ticket", audit_failure)
            with pytest.raises(SQLAlchemyError):
                submit(db, configuration(), "superadmin", key, body())
        db.rollback()
    with Session(engine) as db:
        assert db.scalar(select(SupportTicket).where(SupportTicket.idempotency_key == key)) is None


def test_support_audit_stays_out_of_activity_and_notifications(support_engines):
    from test_postgres import new_case

    from app.activity_capture import capture
    from app.activity_export_access import can_access
    from app.activity_export_requests import ExportScope
    from app.activity_export_requests import submit as enqueue_export
    from app.activity_policy import projected_events
    from app.audit import Event, record_event
    from app.models import ActivityExport, ActivityExportSnapshot, NotificationWork, SearchRun

    _, engine = support_engines

    def capture_payload(export_id):
        with Session(engine) as capture_db:
            snapshot = capture(
                capture_db, export_id, max_rows=10, max_bytes=20000, timeout_ms=10000
            )
            payload = snapshot.payload
            capture_db.commit()
            return payload

    with Session(engine) as db:
        now = datetime.now(UTC)
        run = SearchRun(trigger="scheduled", started_at=now, finished_at=now, outcome="succeeded")
        db.add(run)
        case = new_case(db)
        record_event(
            db,
            Event(
                actor_type="agent",
                action="case.created",
                search_run_id=run.id,
                case_id=case.id,
                article_id=case.article_id,
                new_value={"status": "to_be_reviewed"},
            ),
        )
        scope = ExportScope(kind="run", run_id=run.id)
        originals = {}
        for role in ("user", "superadmin"):
            job, _ = enqueue_export(
                db,
                role,
                uuid4().hex,
                scope,
                filters={},
                refresh=False,
                max_days=31,
                max_queued=20,
            )
            export_id = job.id
            db.commit()
            payload = capture_payload(export_id)
            assert payload["events"]
            originals[role] = (export_id, payload)
        db.commit()
        before = db.scalar(select(func.count()).select_from(NotificationWork))
        receipt = submit(db, configuration(), "superadmin", uuid4(), body())
        internal = db.scalar(
            select(AuditEvent.id).where(AuditEvent.entity_id == str(receipt.ticket_id))
        )
        assert internal is not None
        for role in ("user", "superadmin"):
            for channel in ("activity", "export"):
                events = projected_events(role, channel)
                assert db.scalar(select(events.c.id).where(events.c.id == internal)) is None
        for role, (export_id, original) in originals.items():
            assert can_access(db, db.get_one(ActivityExport, export_id), role, max_scan=100)
            assert db.get_one(ActivityExportSnapshot, export_id).payload == original
            fresh, _ = enqueue_export(
                db,
                role,
                uuid4().hex,
                scope,
                filters={},
                refresh=True,
                max_days=31,
                max_queued=20,
            )
            fresh_id = fresh.id
            db.commit()
            payload = capture_payload(fresh_id)
            assert payload["events"] == original["events"]
            assert "Synthetic details" not in repr(payload)
            assert str(receipt.ticket_id) not in repr(payload)
        assert db.scalar(select(func.count()).select_from(NotificationWork)) == before
        work = claim(db)
        assert work is not None
        assert finalize(db, work[0], work[1], Outcome.PERMANENT)
        db.commit()


def test_body_limit_stops_reading_asgi_chunks(monkeypatch):
    from asyncio import run

    from httpx import ASGITransport, AsyncClient

    monkeypatch.setattr(support_routes, "require_user", lambda _: SessionInfo(role="user"))
    monkeypatch.setattr(support_routes, "Settings", configuration)

    async def content():
        yield b"A" * 8192
        yield b"B" * 8192
        yield b"C"
        pytest.fail("The application consumed more data after crossing the limit")

    async def scenario():
        headers = {"Idempotency-Key": str(uuid4()), "Content-Type": "application/json"}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/support-tickets", content=content(), headers=headers)
        assert response.status_code == 413

    run(scenario())


def test_retry_budget_and_explicit_recovery(support_engines, monkeypatch):
    from contextlib import contextmanager

    from app import recover_support_ticket

    _, engine = support_engines
    settings = configuration()
    with Session(engine) as db:
        receipt = submit(db, settings, "user", uuid4(), body())
        message_id = db.get(SupportTicket, receipt.ticket_id).message_id
    for attempt in range(1, 4):
        with Session(engine) as db:
            row = db.get(SupportTicket, receipt.ticket_id)
            row.next_attempt_at = row.created_at
            claimed = claim(db)
            assert claimed is not None
            ticket_id, token, _ = claimed
            assert ticket_id == receipt.ticket_id
            db.commit()
        with Session(engine) as db:
            assert finalize(db, ticket_id, token, Outcome.TEMPORARY)
            db.commit()
            row = db.get(SupportTicket, ticket_id)
            assert row.attempts == attempt
            assert row.state == ("failed" if attempt == 3 else "pending")

    @contextmanager
    def local_session():
        with Session(engine) as db:
            yield db

    monkeypatch.setattr(recover_support_ticket, "get_session", local_session)
    assert recover_support_ticket.recover(receipt.ticket_id, None, settings)
    with Session(engine) as db:
        row = db.get(SupportTicket, receipt.ticket_id)
        assert row.state == "pending"
        assert row.attempts == 0
        assert row.message_id == message_id
        audit = db.scalars(select(AuditEvent).where(AuditEvent.entity_id == str(row.id))).all()
        assert sum(event.action == "support_ticket.send_attempted" for event in audit) == 3
        work = claim(db)
        assert work is not None
        assert finalize(db, work[0], work[1], Outcome.PERMANENT)
        db.commit()


def test_global_capacity_serializes_role_admission_and_recovery(support_engines, monkeypatch):
    from contextlib import contextmanager
    from threading import Barrier

    from app import recover_support_ticket

    _, engine = support_engines
    settings = configuration(support_queue_limit=1)
    with Session(engine) as db:
        initial = submit(db, settings, "user", uuid4(), body())
        work = claim(db)
        assert work is not None
        assert finalize(db, work[0], work[1], Outcome.FINAL_REPLY_LOST)
        db.commit()

    @contextmanager
    def local_session():
        with Session(engine) as db:
            yield db

    monkeypatch.setattr(recover_support_ticket, "get_session", local_session)
    gate = Barrier(3)

    def admit(role):
        key = uuid4()
        gate.wait(timeout=10)
        with Session(engine) as db:
            try:
                receipt = submit(db, settings, role, key, body())
            except HTTPException as error:
                assert error.status_code == 429
                assert error.detail["code"] == "support_queue_full"
                return None
        return role, key, receipt

    def recover():
        gate.wait(timeout=10)
        return recover_support_ticket.recover(initial.ticket_id, None, settings)

    with ThreadPoolExecutor(max_workers=3) as pool:
        user = pool.submit(admit, "user")
        admin = pool.submit(admit, "superadmin")
        cli = pool.submit(recover)
        winners = [result for future in (user, admin) if (result := future.result())]
        recovered = cli.result()
    assert len(winners) + int(recovered) == 1
    with Session(engine) as db:
        active = db.scalars(
            select(SupportTicket).where(SupportTicket.state.in_(("pending", "sending")))
        ).all()
        assert len(active) == 1
        if winners:
            role, key, receipt = winners[0]
            assert submit(db, settings, role, key, body()) == receipt
    assert not recover_support_ticket.recover(initial.ticket_id, None, settings)
