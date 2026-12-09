import os
import socket
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from celery import Celery
from kombu.exceptions import OperationalError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.activity_export_requests import ExportScope, submit
from app.config import Settings
from app.models import ActivityExport, ActivityExportArtifact, ActivityExportSnapshot, SearchRun


def test_real_worker_resumes_after_capture_process_exit(monkeypatch, tmp_path) -> None:
    broker = os.getenv("TEST_ACTIVITY_REDIS_URL")
    database = os.getenv("TEST_ACTIVITY_WORKER_DB")
    if not broker or not database:
        pytest.skip("Requires dedicated Activity export Redis and PostgreSQL services")
    assert database != Settings().db_name
    monkeypatch.setenv("DB_NAME", database)
    monkeypatch.setenv("JWT_SECRET", "synthetic-activity-worker-secret-for-tests")
    monkeypatch.setenv("STORAGE_PATH", str(tmp_path))
    with monkeypatch.context() as owner:
        owner.setenv("DB_USER", os.environ["TEST_DB_OWNER_USER"])
        owner.setenv("DB_PASSWORD", os.environ["TEST_DB_OWNER_PASSWORD"])
        command.upgrade(Config("alembic.ini"), "head")
    application = create_engine(Settings().database_url)
    queue = f"synthetic-activity-{uuid4().hex}"
    try:
        with Session(application) as db:
            at = datetime.now(UTC)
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
            job.available_at = datetime(2000, 1, 1, tzinfo=UTC)
            export_id = job.id
            db.commit()
        with socket.socket() as unavailable:
            unavailable.bind(("127.0.0.1", 0))
            port = unavailable.getsockname()[1]
            with Celery(broker=f"redis://127.0.0.1:{port}/0") as sender:
                sender.conf.broker_transport_options = {"socket_connect_timeout": 0.3}
                with pytest.raises(OperationalError):
                    sender.send_task("activity_exports.poll", queue=queue, retry=False)
        with Session(application) as db:
            assert db.get_one(ActivityExport, export_id).state == "pending"
        crash = subprocess.run(
            [
                sys.executable,
                "-c",
                "import os; from app import activity_export_work as w; "
                "w._process_artifact = lambda _: os._exit(73); w.poll(w.Settings())",
            ],
            check=False,
            timeout=20,
        )
        assert crash.returncode == 73
        with Session(application) as db:
            snapshot = db.get_one(ActivityExportSnapshot, export_id).payload
            assert db.get_one(ActivityExport, export_id).state == "captured"
        renamed = subprocess.run(
            [
                sys.executable,
                "-c",
                "import os; from app import activity_export_work as w; publish = w.publish\n"
                "def crash(*args):\n"
                "    publish(*args)\n"
                "    os._exit(74)\n"
                "w.publish = crash; w.poll(w.Settings())",
            ],
            check=False,
            timeout=20,
        )
        assert renamed.returncode == 74
        assert len(list((tmp_path / "activity-exports").iterdir())) == 1
        with Session(application) as db:
            row = db.scalar(
                select(ActivityExportArtifact).where(
                    ActivityExportArtifact.snapshot_id == export_id,
                    ActivityExportArtifact.state == "generating",
                )
            )
            assert row is not None and row.storage_key is None
            row.available_at = row.lease_until = datetime.now(UTC) - timedelta(minutes=3)
            db.commit()
        args = [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "app.worker.celery_app",
            "worker",
            "--pool=solo",
            "--concurrency=1",
            "-Q",
            queue,
            "--loglevel=WARNING",
        ]
        with subprocess.Popen(args, env={**os.environ, "REDIS_URL": broker}) as worker:
            try:
                with Celery(broker=broker) as sender:
                    for _ in range(2):
                        sender.send_task("activity_exports.poll", queue=queue, ignore_result=True)
                deadline = monotonic() + 25
                while True:
                    with Session(application) as db:
                        states = db.scalars(
                            select(ActivityExportArtifact.state).where(
                                ActivityExportArtifact.snapshot_id == export_id,
                            )
                        ).all()
                        if states == ["available", "available"]:
                            assert db.get_one(ActivityExportSnapshot, export_id).payload == snapshot
                            break
                    assert worker.poll() is None and monotonic() < deadline
                    sleep(0.1)
            finally:
                if worker.poll() is None:
                    worker.terminate()
                    try:
                        worker.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        worker.kill()
                        worker.wait(timeout=10)
    finally:
        application.dispose()
