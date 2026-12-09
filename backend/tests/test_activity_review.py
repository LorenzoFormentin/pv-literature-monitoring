from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from io import BytesIO
from uuid import uuid4

from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import activity_export_routes, activity_routes, auth
from app.activity_capture import capture
from app.activity_export_access import can_access
from app.activity_export_requests import ExportScope, submit
from app.activity_policy import PROJECTION_VERSION, projected_events
from app.activity_render import SnapshotDocument, document_bytes
from app.audit import AgentDetails, Event, record_event
from app.main import app
from app.models import (
    ActivityExport,
    Case,
    CaseDuplicateCandidate,
    DuplicateCandidate,
    DuplicateObligation,
    DuplicatePause,
    SearchRun,
)
from tests.test_postgres import new_case


def _client(session, monkeypatch, role):
    monkeypatch.setenv("DEMO_PASSPHRASE", "activity-review")
    monkeypatch.setenv("JWT_SECRET", "synthetic-activity-review-signing-key")
    monkeypatch.setattr(auth, "_audit", lambda *_: None)
    monkeypatch.setattr(activity_export_routes, "get_session", session)
    monkeypatch.setattr(activity_routes, "get_session", session)
    client = TestClient(app)
    assert client.post(
        "/auth/login", json={"passphrase": "activity-review", "role": role}
    ).is_success
    return client


def test_version_cursor_crosses_a_revoked_window(activity_engines, monkeypatch):
    @contextmanager
    def session():
        with Session(activity_engines[1]) as db:
            yield db

    client = _client(session, monkeypatch, "user")
    with session() as db:
        rows = [
            ActivityExport(
                role="user",
                scope="date_range",
                range_start=datetime(2001, 1, 1, tzinfo=UTC),
                range_end=datetime(2001, 1, 2, tzinfo=UTC),
                filters={},
                scope_digest=uuid4().hex,
                version=version,
                projection_version=PROJECTION_VERSION if version <= 2 else 1,
            )
            for version in range(1, 25)
        ]
        for row in rows:
            row.scope_digest = rows[0].scope_digest
        db.add_all(rows)
        db.flush()
        anchor, second = rows[0].id, rows[1].id
        db.commit()
    url = f"/activity-exports/{anchor}/versions"
    first = client.get(url).json()
    assert first["items"] == [] and first["next_cursor"]
    token = first["next_cursor"]
    assert client.get(url, params={"cursor": token + "x"}).status_code == 422
    assert (
        client.get(f"/activity-exports/{second}/versions", params={"cursor": token}).status_code
        == 422
    )
    assert [row["id"] for row in client.get(url, params={"cursor": token}).json()["items"]] == [
        second,
        anchor,
    ]
    with session() as db:
        db.get_one(ActivityExport, second).projection_version = 1
        db.commit()
    second_page = client.get(url, params={"cursor": token}).json()
    assert [row["id"] for row in second_page["items"]] == [anchor]
    assert second_page["next_cursor"] is None


def test_pause_context_and_historical_revocation(activity_engines, monkeypatch):
    @contextmanager
    def session():
        with Session(activity_engines[1]) as db:
            yield db

    user = _client(session, monkeypatch, "user")
    admin = _client(session, monkeypatch, "superadmin")
    with session() as db:
        at = datetime.now(UTC)
        older = SearchRun(
            trigger="scheduled",
            started_at=at - timedelta(days=2),
            finished_at=at - timedelta(days=1),
            outcome="failed",
        )
        run = SearchRun(trigger="scheduled", started_at=at, finished_at=at, outcome="failed")
        db.add_all((older, run))
        hidden, visible, third = new_case(db), new_case(db), new_case(db)
        hidden.status = third.status = "excluded_duplicate"
        article_pair = DuplicateCandidate(
            article_low_id=hidden.article_id,
            article_high_id=third.article_id,
            origin_article_id=hidden.article_id,
            search_run_id=older.id,
            evidence={},
        )
        case_pair = CaseDuplicateCandidate(
            case_low_id=hidden.id,
            case_high_id=third.id,
            origin_case_id=hidden.id,
            search_run_id=older.id,
        )
        db.add_all((article_pair, case_pair))
        db.flush()
        result = []
        for kind, article_id, obligations in (
            ("clinical", hidden.article_id, [{"clinical_case_id": hidden.id}]),
            ("duplicate", hidden.article_id, [{"case_candidate_id": case_pair.id}]),
            (
                "clinical",
                visible.article_id,
                [{"clinical_case_id": visible.id}, {"clinical_case_id": hidden.id}],
            ),
            (
                "duplicate",
                third.article_id,
                [{"article_candidate_id": article_pair.id}, {"case_candidate_id": case_pair.id}],
            ),
        ):
            pause = DuplicatePause(
                article_id=article_id, search_run_id=run.id, kind=kind, state="waiting"
            )
            db.add(pause)
            db.flush()
            db.add_all(
                DuplicateObligation(pause_id=pause.id, cycle=1, **fields) for fields in obligations
            )
            event = record_event(
                db,
                Event(
                    actor_type="system",
                    action="duplicate.pause_updated",
                    entity_id=str(pause.id),
                    search_run_id=run.id,
                    new_value={"outcome": "waiting"},
                ),
            )
            result.append(event.id)
        run_id, older_id, visible_id = run.id, older.id, visible.id
        scope = ExportScope(kind="run", run_id=run_id)
        export, _ = submit(
            db, "user", uuid4().hex, scope, filters={}, refresh=False, max_days=31, max_queued=100
        )
        export_id = export.id
        db.commit()
    for role, client in (("user", user), ("superadmin", admin)):
        with session() as db:
            for channel in ("activity", "export"):
                events = projected_events(role, channel)
                rows = db.execute(select(events).where(events.c.id.in_(result))).all()
                assert {row.id: row.work_context_run_id for row in rows} == dict(
                    zip(result, (None, None, run_id, run_id), strict=True)
                )
        filters = {"action": "duplicate.pause_updated"}
        visible_rows = client.get(f"/activity-log/runs/{run_id}/events", params=filters).json()[
            "items"
        ]
        assert len(visible_rows) == 2
        assert all(row["article_id"] is None and row["case_id"] is None for row in visible_rows)
        assert (
            client.get("/activity-log", params=filters | {"run_id": run_id}).json()["items"]
            == visible_rows
        )
        assert (
            client.get(f"/activity-log/runs/{older_id}/events", params=filters).json()["items"]
            == []
        )
    with session() as db:
        snapshot = capture(db, export_id, max_rows=10, max_bytes=20000, timeout_ms=10000)
        assert snapshot.row_count == 2
        db.commit()
    with session() as db:
        db.get_one(Case, visible_id).status = "excluded_duplicate"
        db.commit()
    with session() as db:
        assert not can_access(db, db.get_one(ActivityExport, export_id), "user", max_scan=100)


def test_render_recorded_releases_without_fingerprints(activity_engines, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "synthetic-activity-render-signing-key")
    with Session(activity_engines[1]) as db:
        at = datetime.now(UTC)
        run = SearchRun(trigger="scheduled", started_at=at, finished_at=at, outcome="failed")
        db.add(run)
        item = new_case(db)
        run_id = run.id
        record_event(
            db,
            Event(
                actor_type="agent",
                action="article.screened",
                search_run_id=run_id,
                article_id=item.article_id,
                new_value={"decision": "relevant", "criteria_version": "v3#deadbeef"},
                agent_details=AgentDetails(
                    prompt_version="screening@v2#deadbeef", model="synthetic"
                ),
                reason="synthetic sentinel free text",
            ),
        )
        job, _ = submit(
            db,
            "user",
            uuid4().hex,
            ExportScope(kind="run", run_id=run_id),
            filters={},
            refresh=False,
            max_days=31,
            max_queued=100,
        )
        job_id = job.id
        db.commit()
    with Session(activity_engines[1]) as db:
        payload = capture(db, job_id, max_rows=10, max_bytes=20000, timeout_ms=10000).payload
        snapshot = SnapshotDocument.model_validate(payload)
        word = "\n".join(
            p.text for p in Document(BytesIO(document_bytes(snapshot, "word"))).paragraphs
        )
        json = document_bytes(snapshot, "json").decode()
        assert "Screening criteria: v3" in word and "Prompt: screening@v2" in word
        assert '"release": "v3"' in json and '"release": "screening@v2"' in json
        assert "deadbeef" not in word + json and "synthetic sentinel" not in word + json
