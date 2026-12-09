from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.activity_capture import capture
from app.activity_export_requests import ExportRequestError, ExportScope, submit
from app.audit import Event, record_event
from app.models import ActivityExport, ActivityExportArtifact, ActivityExportSnapshot, SearchRun


def test_capture_versions_and_late_commit(
    activity_engines: tuple[Engine, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, application = activity_engines
    monkeypatch.setenv("JWT_SECRET", "synthetic-activity-capture-secret-for-tests")
    key = uuid4().hex
    with Session(application) as db:
        timestamp = datetime.now(UTC)
        run = SearchRun(
            trigger="scheduled",
            started_at=timestamp - timedelta(days=100),
            finished_at=timestamp - timedelta(days=100),
            outcome="failed",
        )
        db.add(run)
        db.flush()
        run_id = run.id
        db.commit()
    scope = ExportScope(kind="run", run_id=run_id)

    def request(request_key: str, *, refresh: bool = False) -> tuple[int, int, bool]:
        with Session(application) as db:
            job, created = submit(
                db,
                "user",
                request_key,
                scope,
                filters={},
                refresh=refresh,
                max_days=31,
                max_queued=100,
            )
            result = job.id, job.version, created
            db.commit()
            return result

    gate = Barrier(2, timeout=10)

    def concurrent_request() -> tuple[int, int, bool]:
        gate.wait()
        return request(key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(concurrent_request)
        b = pool.submit(concurrent_request)
        first, second = a.result(timeout=15), b.result(timeout=15)
    assert first[:2] == second[:2]
    assert first[1] == 1
    assert {first[2], second[2]} == {True, False}
    export_id = first[0]
    assert request(f"{key}-reuse") == (export_id, 1, False)
    with pytest.raises(ExportRequestError, match="key_conflict"):
        request(key, refresh=True)

    def record(db: Session, label: str) -> int:
        return record_event(
            db,
            Event(
                action="article.discovered",
                actor_type="agent",
                search_run_id=run_id,
                entity_id=f"https://example.invalid/{label}",
                new_value={"unknown": label},
            ),
        ).id

    def snapshot(job_id: int) -> dict:
        with Session(application) as db:
            result = capture(db, job_id, max_rows=10, max_bytes=20000, timeout_ms=10000)
            assert db.scalar(text("SHOW transaction_isolation")) == "repeatable read"
            payload = result.payload
            db.commit()
            return payload

    with Session(application) as late:
        late_id = record(late, "one")
        with Session(application) as early:
            assert record(early, "two") > late_id
            early.commit()
        with Session(application) as limited:
            with pytest.raises(ExportRequestError, match="snapshot_row_limit"):
                capture(limited, export_id, max_rows=0, max_bytes=20000, timeout_ms=10000)
            limited.rollback()
            assert limited.get(ActivityExportSnapshot, export_id) is None
        v1 = snapshot(export_id)
        assert len(v1["events"]) == 1
        late.commit()
    assert snapshot(export_id) == v1
    new_id, version, created = request(f"{key}-refresh", refresh=True)
    assert created and version == 2 and new_id != export_id
    v2 = snapshot(new_id)
    assert len(v2["events"]) == 2
    assert v1["events"][0] in v2["events"]
    assert "example.invalid" not in repr(v2)
    with application.connect() as db:
        assert db.execute(
            text("""
            SELECT has_table_privilege('activity_export_snapshots', 'INSERT'),
                   has_table_privilege('activity_export_snapshots', 'SELECT'),
                   has_table_privilege('activity_export_snapshots', 'UPDATE'),
                   has_table_privilege('activity_export_snapshots', 'DELETE'),
                   has_table_privilege('activity_export_snapshots', 'TRUNCATE')
        """)
        ).one() == (True, True, False, False, False)
    with Session(owner) as db:
        stored = db.get_one(ActivityExportSnapshot, export_id)
        assert stored.payload == v1
        with pytest.raises(DBAPIError, match="immutable"), db.begin_nested():
            db.execute(
                text("DELETE FROM activity_export_snapshots WHERE export_id = :id"),
                {
                    "id": export_id,
                },
            )


def test_date_range_capture_limits_and_retry(
    activity_engines: tuple[Engine, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, application = activity_engines
    monkeypatch.setenv("JWT_SECRET", "synthetic-activity-interval-secret-for-tests")
    key = uuid4().hex
    scope = ExportScope.model_validate(
        {
            "kind": "date_range",
            "first_date": "2001-01-01",
            "last_date": "2001-01-01",
        }
    )
    start, end = scope.bounds()
    assert start is not None and end is not None
    with Session(owner) as db:
        run = SearchRun(trigger="scheduled", started_at=start, finished_at=start, outcome="failed")
        db.add(run)
        db.flush()
        run_id = run.id
        db.execute(text("ALTER TABLE audit_events DISABLE TRIGGER audit_events_stamp"))
        for timestamp in (
            start - timedelta(microseconds=1),
            start,
            end - timedelta(microseconds=1),
            end,
        ):
            db.execute(
                text("""
                INSERT INTO audit_events (
                    occurred_at, actor_type, action, entity_type, entity_id, search_run_id
                )
                VALUES (:at, 'agent', 'article.discovered', 'article', 'synthetic', :run)
            """),
                {"at": timestamp, "run": run_id},
            )
        db.execute(text("ALTER TABLE audit_events ENABLE TRIGGER audit_events_stamp"))
        db.commit()
    with Session(application) as db:
        with pytest.raises(ExportRequestError, match="range_limit"):
            submit(db, "user", key, scope, filters={}, refresh=False, max_days=0, max_queued=100)
        with pytest.raises(ExportRequestError, match="queue_limit"):
            submit(db, "user", key, scope, filters={}, refresh=False, max_days=1, max_queued=0)
        job, _ = submit(
            db,
            "user",
            key,
            scope,
            filters={"run_id": run_id},
            refresh=False,
            max_days=1,
            max_queued=100,
        )
        export_id = job.id
        db.commit()
    with Session(application) as locked:
        assert locked.get(ActivityExport, export_id, with_for_update=True)
        with Session(application) as timed:
            with pytest.raises(DBAPIError) as timeout:
                capture(timed, export_id, max_rows=10, max_bytes=20000, timeout_ms=100)
            assert timeout.value.orig.sqlstate == "25P04"
    with Session(application) as limited:
        with pytest.raises(ExportRequestError, match="snapshot_byte_limit"):
            capture(limited, export_id, max_rows=10, max_bytes=10, timeout_ms=5000)
        limited.rollback()
        assert limited.get(ActivityExportSnapshot, export_id) is None
    with Session(application) as db:
        result = capture(db, export_id, max_rows=10, max_bytes=20000, timeout_ms=5000)
        assert result.row_count == 2
        assert {datetime.fromisoformat(row["occurred_at"]) for row in result.payload["events"]} == {
            start,
            end - timedelta(microseconds=1),
        }

        assert db.scalars(
            select(ActivityExportArtifact.format).where(
                ActivityExportArtifact.snapshot_id == export_id
            )
        ).all() == ["word"]
        db.commit()
