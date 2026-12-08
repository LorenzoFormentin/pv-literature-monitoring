"""Authentication, observed-set reads and safe navigation through the real routes."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_duplicate_review import cases

from app import auth, notification_routes, notification_work
from app.main import app
from app.models import AuditEvent, Case, Notification, NotificationDelivery


@pytest.fixture
def inbox(engines, monkeypatch):
    monkeypatch.setenv("DEMO_PASSPHRASE", "notification-test")
    monkeypatch.setenv("JWT_SECRET", "n" * 32)
    with engines[1].connect() as connection, connection.begin() as tx:

        @contextmanager
        def db_session():
            with Session(connection, join_transaction_mode="create_savepoint") as db:
                yield db

        monkeypatch.setattr(auth, "get_session", db_session)
        monkeypatch.setattr(notification_routes, "get_session", db_session)
        clients = {}
        for role in ("user", "superadmin"):
            client = TestClient(app)
            assert (
                client.post(
                    "/auth/login", json={"passphrase": "notification-test", "role": role}
                ).status_code
                == 200
            )
            clients[role] = client
        yield db_session, clients
        tx.rollback()


def publish(db, case_id):
    key = uuid4().hex
    notification_work.publish(db, "case_available", key, func.clock_timestamp(), case_id=case_id)
    return db.scalar(select(Notification.id).where(Notification.key == key))


def test_read_all_marks_only_pages_observed_and_role_bound(inbox):
    db_session, clients = inbox
    user, admin = clients["user"], clients["superadmin"]
    assert TestClient(app).get("/notifications").status_code == 401
    assert (
        user.get("/notifications", headers={"X-Notification-Role": "superadmin"}).status_code == 409
    )
    with db_session() as db:
        target = cases(db, "to_be_reviewed")[0]
        case_id = target.id
        first, second = publish(db, case_id), publish(db, case_id)
        db.commit()
    before = user.get("/notifications/unread-count").json()["count"]
    page_response = user.get("/notifications", params={"limit": 1})
    assert page_response.headers["cache-control"] == "private, no-store"
    initial = page_response.json()
    assert initial["items"][0]["id"] == second
    cursor = initial["next_cursor"]
    assert admin.get("/notifications", params={"cursor": cursor}).status_code == 422
    assert (
        user.get("/notifications", params={"cursor": cursor, "status": "unread"}).status_code == 422
    )
    following = user.get("/notifications", params={"limit": 1, "cursor": cursor}).json()
    assert following["items"][0]["id"] == first
    observed = {"observations": [initial["observation_token"], following["observation_token"]]}
    with db_session() as db:
        newest = publish(db, case_id)
        db.commit()
    assert admin.post("/notifications/read-all", json=observed).status_code == 422
    assert (
        user.post(
            "/notifications/read-all", json=observed, headers={"Origin": "https://example.invalid"}
        ).status_code
        == 403
    )
    assert user.post("/notifications/read-all", json=observed).json() == {"read": 2}
    assert user.post("/notifications/read-all", json=observed).json() == {"read": 0}
    assert user.get("/notifications/unread-count").json()["count"] == before - 1
    assert (
        user.get("/notifications", params={"status": "unread", "limit": 1}).json()["items"][0]["id"]
        == newest
    )
    with db_session() as db:
        assert db.get_one(NotificationDelivery, (first, "superadmin")).read_at is None
        original_read = db.get_one(NotificationDelivery, (first, "user")).read_at
        assert original_read is not None
    assert user.put(f"/notifications/{first}/read", json={}).json() == {"read": 0}
    with db_session() as db:
        assert db.get_one(NotificationDelivery, (first, "user")).read_at == original_read
        events = db.scalars(
            select(AuditEvent).where(AuditEvent.action == "notification.read_all")
        ).all()
        assert sum(event.new_value["notification_ids"] == [first, second] for event in events) == 1


def test_direct_id_and_audit_failure_leave_read_state_unchanged(inbox, monkeypatch):
    db_session, clients = inbox
    user = clients["user"]
    with db_session() as db:
        item = cases(db, "to_be_reviewed")[0]
        case_id = item.id
        notification_id = publish(db, case_id)
        admin_only = Notification(
            kind="search_failed", key=uuid4().hex, occurred_at=func.clock_timestamp()
        )
        db.add(admin_only)
        db.flush()
        db.add(
            NotificationDelivery(
                notification_id=admin_only.id,
                role="superadmin",
                published_at=admin_only.published_at,
            )
        )
        forbidden_id = admin_only.id
        db.commit()
    denied = user.put(f"/notifications/{forbidden_id}/read", json={})
    assert denied.status_code == 404
    assert denied.json() == user.put("/notifications/9223372036854775807/read", json={}).json()

    def fail_audit(*_args):
        raise RuntimeError("Injected audit failure")

    monkeypatch.setattr(notification_routes, "record_event", fail_audit)
    with pytest.raises(RuntimeError, match="Injected audit failure"):
        user.put(f"/notifications/{notification_id}/read", json={})
    with db_session() as db:
        assert db.get_one(NotificationDelivery, (notification_id, "user")).read_at is None
        db.get_one(Case, case_id).status = "excluded_duplicate"
        db.commit()
    latest = user.get("/notifications", params={"limit": 1}).json()["items"][0]
    assert latest["id"] == notification_id
    assert latest["destination"] is None
    assert latest["destination_state"] == "superseded"


def test_observed_reads_ignore_late_commit_below_an_observed_id(engines, monkeypatch):
    engine = engines[1]
    monkeypatch.setenv("DEMO_PASSPHRASE", "notification-test")
    monkeypatch.setenv("JWT_SECRET", "n" * 32)

    @contextmanager
    def db_session():
        with Session(engine) as db:
            yield db

    monkeypatch.setattr(auth, "get_session", db_session)
    monkeypatch.setattr(notification_routes, "get_session", db_session)
    clients = [TestClient(app), TestClient(app)]
    for client in clients:
        assert (
            client.post(
                "/auth/login", json={"passphrase": "notification-test", "role": "user"}
            ).status_code
            == 200
        )
    with Session(engine) as db:
        case_id = cases(db, "to_be_reviewed")[0].id
        db.commit()
    with Session(engine) as late:
        late_id = publish(late, case_id)
        with Session(engine) as immediate:
            observed_id = publish(immediate, case_id)
            immediate.commit()
        page = clients[0].get("/notifications", params={"limit": 1}).json()
        assert page["items"][0]["id"] == observed_id > late_id
        late.commit()

    ready = Barrier(2, timeout=10)

    def mark(client):
        ready.wait()
        response = client.post(
            "/notifications/read-all", json={"observations": [page["observation_token"]]}
        )
        assert response.status_code == 200
        return response.json()["read"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(mark, clients)) == [0, 1]
    with Session(engine) as db:
        assert db.get_one(NotificationDelivery, (late_id, "user")).read_at is None
        count = db.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.action == "notification.read_all",
                AuditEvent.new_value["notification_ids"].contains([observed_id]),
            )
        )
        assert count == 1
