from contextlib import contextmanager
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session
from test_notification_api import inbox as inbox
from test_notification_api import publish

from app import activity_routes, auth
from app.audit import Event, record_event
from app.main import app
from app.models import SearchRun
from tests.test_postgres import new_case


def test_notification_reads_stay_inside_the_role_inbox(inbox, monkeypatch) -> None:
    db_session, clients = inbox
    monkeypatch.setattr(activity_routes, "get_session", db_session)
    test_start = datetime.now(UTC).isoformat()
    with db_session() as db:
        target = new_case(db)
        case_id = target.id
        article_id = target.article_id
        run = SearchRun(trigger="scheduled")
        db.add(run)
        db.flush()
        run_id = run.id
        first, second = publish(db, case_id), publish(db, case_id)
        db.commit()
    cursors = {}
    for role, client in clients.items():
        other = "superadmin" if role == "user" else "user"
        assert client.put(f"/notifications/{first}/read", json={}).json() == {"read": 1}
        observed = client.get("/notifications", params={"status": "unread", "limit": 1}).json()
        assert [item["id"] for item in observed["items"]] == [second]
        command = {"observations": [observed["observation_token"]]}
        assert client.post("/notifications/read-all", json=command).json() == {"read": 1}
        assert client.post("/notifications/read-all", json=command).json() == {"read": 0}
        params = {"category": "notification", "actor": "user", "role": role, "start": test_start}
        rows = client.get("/activity-log", params=params).json()["items"]
        assert {row["action"] for row in rows} == {"notification.read", "notification.read_all"}
        assert all(
            row["actor_role"] == role
            and not row["relations"]
            and all(row[name] is None for name in ("run_id", "case_id", "article_id", "source_id"))
            for row in rows
        )
        for action in ("notification.read", "notification.read_all"):
            query = params | {"action": action, "q": action}
            assert len(client.get("/activity-log", params=query).json()["items"]) == 1
            assert client.get("/activity-log", params=query | {"role": other}).json()["items"] == []
            assert (
                client.get("/activity-log", params=query | {"run_id": run_id}).json()["items"] == []
            )
            for resource, resource_id in (
                ("case", case_id),
                ("article", article_id),
                ("run", run_id),
            ):
                assert (
                    client.get(
                        "/activity-log",
                        params=query | {"resource": resource, "resource_id": resource_id},
                    ).json()["items"]
                    == []
                )
        cursor_query = {"category": "notification", "limit": 1, "start": test_start}
        cursor_page = client.get("/activity-log", params=cursor_query).json()
        cursors[role] = cursor_page["next_cursor"]
        assert cursors[role]
        following = client.get(
            "/activity-log", params=cursor_query | {"cursor": cursors[role]}
        ).json()
        assert following["items"][0]["reference"] != cursor_page["items"][0]["reference"]
        assert following["next_cursor"] is None
        assert (
            client.get(f"/activity-log/events/{cursor_page['items'][0]['reference']}").status_code
            == 404
        )
        assert (
            client.get(f"/activity-log/runs/{run_id}/events", params=params).json()["items"] == []
        )
    assert (
        clients["user"]
        .get(
            "/activity-log",
            params={
                "category": "notification",
                "limit": 1,
                "cursor": cursors["superadmin"],
            },
        )
        .status_code
        == 422
    )


def test_identical_audit_timestamps_use_stable_tiebreakers(
    activity_engines: tuple[Engine, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEMO_PASSPHRASE", "activity-tie-test")
    monkeypatch.setenv("JWT_SECRET", "synthetic-activity-tie-secret-for-test")
    monkeypatch.setattr(auth, "_audit", lambda *_: None)
    with Session(activity_engines[0]) as db:

        @contextmanager
        def db_session():
            yield db

        monkeypatch.setattr(activity_routes, "get_session", db_session)
        moment = datetime.now(UTC)
        db.add(SearchRun(trigger="scheduled", started_at=moment))
        db.flush()
        # Owner-only, rolled-back DDL for synthetic INSERTs. No existing event changes.
        db.execute(text("ALTER TABLE audit_events DISABLE TRIGGER audit_events_stamp"))
        for _ in range(7):
            db.execute(
                text("""
                INSERT INTO audit_events
                    (occurred_at, actor_type, actor_role, action, entity_type, entity_id)
                VALUES (:at, 'user', 'user', 'notification.read', 'notification', 'synthetic-tie')
            """),
                {"at": moment},
            )
        db.execute(text("ALTER TABLE audit_events ENABLE TRIGGER audit_events_stamp"))
        with TestClient(app) as client:
            assert client.post(
                "/auth/login", json={"passphrase": "activity-tie-test", "role": "user"}
            ).is_success
            query = {"start": moment.isoformat(), "limit": 2}
            traversal = []
            while True:
                page = client.get("/activity-log", params=query).json()
                traversal.extend(page["items"])
                if page["next_cursor"] is None:
                    break
                assert len(traversal) < 9
                query["cursor"] = page["next_cursor"]
            whole = client.get("/activity-log", params={"start": moment.isoformat()}).json()
            assert traversal == whole["items"]
            assert len({row["reference"] for row in traversal}) == 8
            assert sum(row["kind"] == "run" for row in traversal) == 1
            assert len({row["occurred_at"] for row in traversal}) == 1
        db.rollback()


def test_live_cursor_can_pass_an_uncommitted_event(
    activity_engines: tuple[Engine, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = activity_engines[1]
    monkeypatch.setenv("DEMO_PASSPHRASE", "activity-late-test")
    monkeypatch.setenv("JWT_SECRET", "synthetic-activity-late-secret-for-test")
    monkeypatch.setattr(auth, "_audit", lambda *_: None)

    @contextmanager
    def db_session():
        with Session(engine) as db:
            yield db

    monkeypatch.setattr(activity_routes, "get_session", db_session)
    sample = Event(
        actor_type="user",
        actor_role="superadmin",
        action="session.signed_out",
        entity_id="synthetic-t26-late-commit",
    )
    with TestClient(app) as client, Session(engine) as late:
        assert client.post(
            "/auth/login",
            json={
                "passphrase": "activity-late-test",
                "role": "superadmin",
            },
        ).is_success
        with Session(engine) as initial:
            older = record_event(initial, sample).occurred_at
            initial.commit()
        late_time = record_event(late, sample).occurred_at
        with Session(engine) as immediate:
            newest = record_event(immediate, sample).occurred_at
            immediate.commit()
        assert older < late_time < newest
        params = {"action": "session.signed_out", "start": older.isoformat(), "limit": 1}
        first = client.get("/activity-log", params=params).json()
        second = client.get(
            "/activity-log", params=params | {"cursor": first["next_cursor"]}
        ).json()
        assert second["next_cursor"] is None
        assert datetime.fromisoformat(second["items"][0]["occurred_at"]) == older
        late.commit()
        refreshed = client.get("/activity-log", params=params | {"limit": 10}).json()
        assert [datetime.fromisoformat(item["occurred_at"]) for item in refreshed["items"]] == [
            newest,
            late_time,
            older,
        ]
