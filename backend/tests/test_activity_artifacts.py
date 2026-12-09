from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from io import BytesIO
from threading import Barrier
from uuid import uuid4

import pytest
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app import activity_export_routes, activity_export_work, auth
from app.activity_capture import capture
from app.activity_export_requests import ExportRequestError, ExportScope, submit
from app.audit import Action, Event, record_event
from app.config import Settings
from app.main import app
from app.models import (
    ActivityExport,
    ActivityExportArtifact,
    ActivityExportSnapshot,
    AuditEvent,
    Case,
    DuplicateObligation,
    DuplicatePause,
    SearchRun,
)
from app.requeue_activity_export import requeue
from tests.test_postgres import new_case


@pytest.mark.parametrize("failed_format", ["word", "json"])
def test_independent_publication_exact_download_and_recovery(
    activity_engines: tuple[Engine, Engine], monkeypatch, tmp_path, failed_format: str
) -> None:
    application = activity_engines[1]
    monkeypatch.setenv("DEMO_PASSPHRASE", "activity-artifact")
    monkeypatch.setenv("JWT_SECRET", "synthetic-activity-artifact-secret")
    monkeypatch.setenv("STORAGE_PATH", str(tmp_path))
    monkeypatch.setattr(auth, "_audit", lambda *_: None)
    settings = Settings()

    @contextmanager
    def sessions():
        with Session(application) as db:
            yield db

    monkeypatch.setattr(activity_export_routes, "get_session", sessions)
    monkeypatch.setattr(activity_export_work, "get_session", sessions)
    old = datetime(2000, 1, 1, tzinfo=UTC)
    with sessions() as db:
        run = SearchRun(trigger="scheduled", started_at=old, finished_at=old, outcome="failed")
        db.add(run)
        case = new_case(db)
        case_id = case.id
        related_case = new_case(db)
        related_id = related_case.id
        pause = DuplicatePause(
            article_id=related_case.article_id,
            search_run_id=run.id,
            kind="clinical",
            state="waiting",
        )
        db.add(pause)
        db.flush()
        db.add(DuplicateObligation(pause_id=pause.id, clinical_case_id=related_id, cycle=1))
        record_event(
            db,
            Event(
                actor_type="system",
                action="duplicate.pause_updated",
                entity_id=str(pause.id),
                search_run_id=run.id,
                new_value={"outcome": "waiting"},
            ),
        )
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
        record_event(
            db,
            Event(
                actor_type="system",
                action="search_run.completed",
                search_run_id=run.id,
                entity_id=str(run.id),
                new_value={"outcome": "failed"},
            ),
        )
        job, _ = submit(
            db,
            "user",
            uuid4().hex,
            ExportScope(kind="run", run_id=run.id),
            filters={},
            refresh=False,
            max_days=31,
            max_queued=100,
        )
        export_id = job.id
        db.commit()
    with sessions() as db:
        expected = capture(
            db,
            export_id,
            max_rows=10,
            max_bytes=20000,
            timeout_ms=10000,
        ).payload
        for row in db.scalars(
            select(ActivityExportArtifact).where(ActivityExportArtifact.snapshot_id == export_id)
        ):
            row.available_at = old
        db.commit()
    renderer = activity_export_work.document_bytes

    def render(payload, format_name):
        if format_name == failed_format:
            raise ExportRequestError("synthetic_format_failure")
        return renderer(payload, format_name)

    with monkeypatch.context() as fault:
        fault.setattr(activity_export_work, "document_bytes", render)
        assert activity_export_work._process_artifact(settings)
        assert activity_export_work._process_artifact(settings)
    ready_format = "word" if failed_format == "json" else "json"
    prefix = f"/activity-exports/{export_id}/artifacts"
    with TestClient(app) as client:
        assert client.post(
            "/auth/login", json={"passphrase": "activity-artifact", "role": "user"}
        ).is_success
        intact = client.get(f"{prefix}/{ready_format}/1/download")
        assert intact.status_code == 200 and "attachment;" in intact.headers["content-disposition"]
        if ready_format == "json":
            assert intact.json()["snapshot_id"] == expected["snapshot_id"]
            assert intact.json()["events"] == expected["events"]
        else:
            assert f"Snapshot {export_id}" in Document(BytesIO(intact.content)).paragraphs[1].text
        assert client.get(f"{prefix}/{failed_format}/1/download").status_code == 409
        with sessions() as db:
            assert requeue(db, export_id, failed_format, settings) == 2
            db.flush()
            delta = db.scalar(
                select(ActivityExportArtifact).where(
                    ActivityExportArtifact.snapshot_id == export_id,
                    ActivityExportArtifact.format == failed_format,
                    ActivityExportArtifact.version == 2,
                )
            )
            assert delta is not None
            delta_id = delta.id
            delta.available_at = old
            db.commit()
        publish = activity_export_work.publish

        def crash_after_rename(*args):
            publish(*args)
            raise SystemExit("Synthetic crash after rename")

        with monkeypatch.context() as fault:
            fault.setattr(activity_export_work, "publish", crash_after_rename)
            with pytest.raises(SystemExit, match="after rename"):
                activity_export_work._process_artifact(settings)
        assert len(list((tmp_path / "activity-exports").iterdir())) == 2
        with sessions() as db:
            delta = db.get_one(ActivityExportArtifact, delta_id)
            assert delta.state == "generating" and delta.storage_key is None
            delta.available_at = delta.lease_until = datetime.now(UTC) - timedelta(minutes=3)
            delta.available_at = old
            db.commit()

        def reassign_after_rename(*args):
            metadata = publish(*args)
            with sessions() as db:
                taken = db.get_one(ActivityExportArtifact, delta_id)
                taken.attempt_token = "new-synthetic-owner"
                taken.lease_until = datetime.now(UTC) + timedelta(minutes=1)
                db.commit()
            return metadata

        with monkeypatch.context() as fault:
            fault.setattr(activity_export_work, "publish", reassign_after_rename)
            assert activity_export_work._process_artifact(settings)
        with sessions() as db:
            taken = db.get_one(ActivityExportArtifact, delta_id)
            assert taken.state == "generating" and taken.storage_key is None
            assert taken.attempt_token == "new-synthetic-owner"
            taken.lease_until = datetime.now(UTC) - timedelta(minutes=1)
            taken.available_at = old
            db.commit()
        assert activity_export_work._process_artifact(settings)
        url = f"{prefix}/{failed_format}/2/download"
        assert client.get(url).status_code == 200
        assert client.get(f"{prefix}/{failed_format}/1/download").status_code == 409
        with sessions() as db:
            saved = db.get_one(ActivityExportArtifact, delta_id)
            file = tmp_path / "activity-exports" / saved.storage_key
            assert db.get_one(ActivityExportSnapshot, export_id).payload == expected

        @contextmanager
        def rolled_back_commit():
            with Session(application) as db:

                def unavailable():
                    raise RuntimeError("Injected commit rejection")

                db.commit = unavailable
                yield db

        with monkeypatch.context() as fault:
            fault.setattr(activity_export_routes, "get_session", rolled_back_commit)
            with TestClient(app, raise_server_exceptions=False) as failing:
                failing.cookies.update(client.cookies)
                response = failing.get(url)
                assert response.status_code == 500 and "content-disposition" not in response.headers
        with sessions() as db:
            events = db.scalars(
                select(AuditEvent).where(
                    AuditEvent.entity_id == str(export_id),
                    AuditEvent.action == Action.EXPORT_DOWNLOADED,
                )
            ).all()
            assert len(events) == 2
        original = file.read_bytes()
        file.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        assert client.get(url).status_code == 409
        file.unlink()
        assert client.get(url).status_code == 409
        file.write_bytes(original)
        read = activity_export_routes.verified_bytes

        def revoke_during_read(*args):
            buffered = read(*args)
            with sessions() as db:
                db.get_one(Case, case_id).status = "excluded_duplicate"
                db.commit()
            return buffered

        with monkeypatch.context() as fault:
            fault.setattr(activity_export_routes, "verified_bytes", revoke_during_read)
            response = client.get(url)
            assert response.status_code == 404 and "content-disposition" not in response.headers
        with sessions() as db:
            assert (
                len(
                    db.scalars(
                        select(AuditEvent).where(
                            AuditEvent.entity_id == str(export_id),
                            AuditEvent.action == Action.EXPORT_DOWNLOADED,
                        )
                    ).all()
                )
                == 2
            )
        with sessions() as db:
            db.get_one(Case, case_id).status = "to_be_reviewed"
            db.commit()

        def change_metadata_during_read(*args):
            buffered = read(*args)
            with sessions() as db:
                row = db.get_one(ActivityExportArtifact, delta_id)
                row.size += 1
                db.commit()
            return buffered

        with monkeypatch.context() as fault:
            fault.setattr(activity_export_routes, "verified_bytes", change_metadata_during_read)
            response = client.get(url)
            assert response.status_code == 409 and "content-disposition" not in response.headers
        with sessions() as db:
            db.get_one(ActivityExportArtifact, delta_id).size = len(original)
            db.commit()

        def revoke_indirect_during_read(*args):
            buffered = read(*args)
            with sessions() as db:
                db.get_one(Case, related_id).status = "excluded_duplicate"
                db.commit()
            return buffered

        with monkeypatch.context() as fault:
            fault.setattr(activity_export_routes, "verified_bytes", revoke_indirect_during_read)
            response = client.get(url)
            assert response.status_code == 404 and "content-disposition" not in response.headers
        with sessions() as db:
            db.get_one(Case, related_id).status = "to_be_reviewed"
            db.commit()

        authorized = activity_export_routes._authorized
        authorizations = 0

        def revoke_after_final_view(*args):
            nonlocal authorizations
            result = authorized(*args)
            authorizations += 1
            if authorizations == 2:
                with sessions() as db:
                    db.get_one(Case, case_id).status = "excluded_duplicate"
                    db.commit()
            return result

        with monkeypatch.context() as fault:
            fault.setattr(activity_export_routes, "_authorized", revoke_after_final_view)
            allowed = client.get(url)
            assert allowed.status_code == 200 and allowed.content == original
        assert authorizations == 2
        assert client.get(url).status_code == 404


def test_capture_limit_is_visible_and_recovery_keeps_version(
    activity_engines: tuple[Engine, Engine],
    monkeypatch,
    tmp_path,
) -> None:
    application = activity_engines[1]
    monkeypatch.setenv("DEMO_PASSPHRASE", "activity-limit")
    monkeypatch.setenv("JWT_SECRET", "synthetic-activity-queue-limit-test")
    monkeypatch.setenv("STORAGE_PATH", str(tmp_path))
    monkeypatch.setattr(auth, "_audit", lambda *_: None)

    @contextmanager
    def sessions():
        with Session(application) as db:
            yield db

    monkeypatch.setattr(activity_export_routes, "get_session", sessions)
    monkeypatch.setattr(activity_export_work, "get_session", sessions)
    at = datetime(1900, 1, 1, tzinfo=UTC)
    with sessions() as db:
        run = SearchRun(trigger="scheduled", started_at=at, finished_at=at, outcome="failed")
        db.add(run)
        db.flush()
        job, _ = submit(
            db,
            "user",
            uuid4().hex,
            ExportScope(kind="run", run_id=run.id),
            filters={},
            refresh=False,
            max_days=31,
            max_queued=100,
        )
        export_id = job.id
        job.available_at = at
        db.commit()
    assert activity_export_work._process_capture(Settings(activity_export_max_snapshot_bytes=1))
    with TestClient(app) as client:
        assert client.post(
            "/auth/login", json={"passphrase": "activity-limit", "role": "user"}
        ).is_success
        status = client.get(f"/activity-exports/{export_id}")
        assert status.status_code == 200 and status.json()["state"] == "failed"
        assert status.json()["failure_code"] == "snapshot_byte_limit"
    with sessions() as db:
        assert db.get(ActivityExportSnapshot, export_id) is None
        assert requeue(db, export_id, None, Settings()) == 1
        db.get_one(ActivityExport, export_id).available_at = at
        db.commit()
    assert activity_export_work._process_capture(Settings())
    with sessions() as db:
        job = db.get_one(ActivityExport, export_id)
        assert job.state == "captured" and job.version == 1 and job.failure_code is None
        job_scope = ExportScope(kind="run", run_id=job.run_id)
        with pytest.raises(ExportRequestError, match="queue_limit"):
            submit(
                db,
                "user",
                uuid4().hex,
                job_scope,
                filters={},
                refresh=True,
                max_days=31,
                max_queued=1,
            )
    with sessions() as db:
        seed, _ = submit(
            db,
            "superadmin",
            uuid4().hex,
            job_scope,
            filters={},
            refresh=False,
            max_days=31,
            max_queued=100,
        )
        seed_id = seed.id
        db.commit()
    with sessions() as db:
        capture(db, seed_id, max_rows=10, max_bytes=20000, timeout_ms=10000)
        db.commit()
    barrier = Barrier(2, timeout=5)

    def competing_request() -> str:
        barrier.wait()
        with sessions() as db:
            try:
                submit(
                    db,
                    "superadmin",
                    uuid4().hex,
                    job_scope,
                    filters={},
                    refresh=True,
                    max_days=31,
                    max_queued=2,
                )
            except ExportRequestError as failure:
                return failure.code
            db.commit()
            return "accepted"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(competing_request) for _ in range(2)]
        assert sorted(future.result(timeout=10) for future in futures) == [
            "accepted",
            "queue_limit",
        ]
