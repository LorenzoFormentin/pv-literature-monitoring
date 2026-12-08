"""Block 2 checks against committed PostgreSQL state and isolated report storage."""

import hashlib
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from threading import Event, current_thread
from time import monotonic, sleep
from uuid import uuid4

import pytest
from docx import Document
from fastapi import HTTPException
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import DBAPIError
from test_case_dedup import concurrent_sessions as concurrent_sessions
from test_postgres import new_case

from app import case_reports as reports
from app.clinical_decisions import Approval, approve_case
from app.config import Settings
from app.models import AuditEvent, CaseReport, CaseRevision, ClinicalDecision

WORKER = """
import sys
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from unittest.mock import patch
from docx.document import Document
from docx.opc.phys_pkg import _ZipPkgWriter
from app import case_reports as reports
from app.worker import poll_case_reports

stage, signal = sys.argv[1:]
def park():
    Path(signal).touch()
    Event().wait()

session = reports.get_session
digest = reports.template_digest
heading = Document.add_heading
write = _ZipPkgWriter.write
replace = reports.os.replace

@contextmanager
def after_claim():
    with session() as db:
        yield db
    park()

def before_render():
    park()
    return digest()

def during_render(self, *args, **kwargs):
    heading(self, *args, **kwargs)
    park()

def during_write(self, *args, **kwargs):
    write(self, *args, **kwargs)
    self._zipf.fp.flush()
    park()

def after_publication(*args):
    replace(*args)
    park()

target, name, hook = {
    "claim": (reports, "get_session", after_claim),
    "before_render": (reports, "template_digest", before_render),
    "render": (Document, "add_heading", during_render),
    "write": (_ZipPkgWriter, "write", during_write),
    "publish": (reports.os, "replace", after_publication),
}[stage]
with patch.object(target, name, hook):
    poll_case_reports.run()
"""


@pytest.fixture
def job(concurrent_sessions, tmp_path, monkeypatch):
    sessions = concurrent_sessions
    monkeypatch.setattr(reports, "get_session", sessions)
    settings = Settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32)
    with sessions() as db:
        case = new_case(db)
        case.synthetic_fixture = True
        request = Approval(
            expected_version=0,
            justification="Synthetic rationale",
            attested=True,
            citation={"title": "Synthetic approved citation"},
        )
        key = uuid4().hex
        with pytest.raises(HTTPException) as disclosure, db.begin_nested():
            approve_case(db, case.id, "user", key, request, settings)
        request = request.model_copy(
            update={"coverage_token": disclosure.value.detail["coverage_token"]}
        )
        approve_case(db, case.id, "user", key, request, settings)
        report_id = db.scalars(select(CaseReport.id).where(CaseReport.case_id == case.id)).one()
        case_id = case.id
        db.commit()
    root = tmp_path / "storage"
    url = sessions.kw["bind"].url
    env = {
        **os.environ,
        "DB_HOST": url.host,
        "DB_PORT": str(url.port),
        "DB_NAME": url.database,
        "DB_USER": url.username,
        "DB_PASSWORD": url.password,
        "STORAGE_PATH": str(root),
    }
    return sessions, case_id, report_id, root, env


def make_due(sessions, report_id):
    # Advance only the synthetic schedule, without replacing the recovery command.
    with sessions() as db:
        db.get_one(CaseReport, report_id).available_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()


def check_unavailable(sessions, case_id, report_id, root):
    with sessions() as db:
        with pytest.raises(HTTPException) as error:
            reports.download(db, case_id, report_id, "user", root)
        assert error.value.detail == {"code": "report_unavailable"}
        assert db.get_one(ClinicalDecision, case_id).outcome == "approved"


def check_published(sessions, case_id, report_id, root, attempts):
    with sessions() as db:
        report = db.get_one(CaseReport, report_id)
        assert report.state == "available" and report.lease is None
        assert report.attempts == attempts
        archive = root / "reports" / report.storage_key
        data = archive.read_bytes()
        assert report.sha256 == hashlib.sha256(data).hexdigest()
        assert report.size == len(data)
        assert reports.download(db, case_id, report_id, "user", root).body == data
        assert any("Synthetic approved citation" in p.text for p in Document(archive).paragraphs)
        decision = db.get_one(ClinicalDecision, case_id)
        assert decision.outcome == "approved" and decision.version == 1
        revision = db.get_one(CaseRevision, (case_id, 1))
        assert revision.snapshot["citation"]["title"] == "Synthetic approved citation"
        assert db.scalar(select(func.count()).select_from(ClinicalDecision)) == 1
        generated = db.scalars(
            select(AuditEvent).where(AuditEvent.action == "case.report_generated")
        ).all()
        assert [event.new_value["report_id"] for event in generated] == [report_id]
        return report.storage_key


@pytest.mark.parametrize("stage", ["claim", "before_render", "render", "write", "publish"])
def test_report_process_killed_at_worker_boundary(job, tmp_path, stage):
    sessions, case_id, report_id, root, env = job
    signal = tmp_path / "worker-reached-boundary"
    with subprocess.Popen([sys.executable, "-c", WORKER, stage, str(signal)], env=env) as process:
        try:
            deadline = monotonic() + 15
            while not signal.exists():
                assert process.poll() is None and monotonic() < deadline
                sleep(0.02)
            with sessions() as db:
                report = db.get_one(CaseReport, report_id)
                assert report.state == "generating" and report.attempts == 1 and report.lease
                lease = report.lease
                assert report.storage_key is None
            check_unavailable(sessions, case_id, report_id, root)
        finally:
            if process.poll() is None:
                process.kill()
            assert process.wait(timeout=10) != 0
    artifacts = list((root / "reports").glob("*"))
    suffix = {"write": ".tmp", "publish": ".docx"}.get(stage)
    assert [item.name for item in artifacts] == ([f"{report_id}-{lease}{suffix}"] if suffix else [])
    make_due(sessions, report_id)
    assert reports.process_report(root)
    published = check_published(sessions, case_id, report_id, root, 2)
    assert published != f"{report_id}-{lease}.docx"


def test_report_commit_rejected_by_deferred_postgres_trigger(job):
    sessions, case_id, report_id, root, _ = job
    with sessions.begin() as db:
        db.execute(
            text("""
            CREATE FUNCTION reject_test_report_commit() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'synthetic deferred constraint' USING ERRCODE = '23514';
            END $$
        """)
        )
        db.execute(
            text("""
            CREATE CONSTRAINT TRIGGER reject_test_report_commit AFTER UPDATE ON case_reports
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.state = 'available')
            EXECUTE FUNCTION reject_test_report_commit()
        """)
        )
    with pytest.raises(DBAPIError) as failed:
        reports.process_report(root)
    assert failed.value.orig.sqlstate == "23514"
    [orphan] = list((root / "reports").glob("*.docx"))
    with sessions.begin() as db:
        report = db.get_one(CaseReport, report_id)
        assert report.state == "generating" and report.attempts == 1
        assert report.storage_key is None and report.lease in orphan.name
        assert (
            db.scalar(select(AuditEvent.id).where(AuditEvent.action == "case.report_generated"))
            is None
        )
        db.execute(text("DROP TRIGGER reject_test_report_commit ON case_reports"))
    check_unavailable(sessions, case_id, report_id, root)
    make_due(sessions, report_id)
    assert reports.process_report(root)
    assert check_published(sessions, case_id, report_id, root, 2) != orphan.name
    assert orphan.exists()


@pytest.mark.parametrize("old_first", [False, True])
def test_reclaimed_report_fences_obsolete_attempt(job, monkeypatch, old_first):
    sessions, case_id, report_id, root, _ = job
    old_ready, new_ready = Event(), Event()
    release_old, release_new = Event(), Event()
    replace = reports.os.replace

    def gate(source, target):
        if current_thread().name.startswith("obsolete"):
            old_ready.set()
            assert release_old.wait(15)
        else:
            new_ready.set()
            assert release_new.wait(15)
        return replace(source, target)

    monkeypatch.setattr(reports.os, "replace", gate)
    with (
        ThreadPoolExecutor(max_workers=1, thread_name_prefix="obsolete") as old_pool,
        ThreadPoolExecutor(max_workers=1, thread_name_prefix="replacement") as new_pool,
    ):
        old = old_pool.submit(reports.process_report, root)
        try:
            assert old_ready.wait(10)
            assert not reports.process_report(root)
            make_due(sessions, report_id)
            new = new_pool.submit(reports.process_report, root)
            assert new_ready.wait(10)
            if old_first:
                release_old.set()
                assert old.result(timeout=10)
                check_unavailable(sessions, case_id, report_id, root)
            release_new.set()
            assert new.result(timeout=10)
            published = check_published(sessions, case_id, report_id, root, 2)
        finally:
            release_old.set()
            release_new.set()
        assert old.result(timeout=10)
    assert check_published(sessions, case_id, report_id, root, 2) == published
    assert len(list((root / "reports").glob("*.docx"))) == 2


def test_concurrent_report_claim_skips_locked_row(job, monkeypatch):
    sessions, case_id, report_id, root, _ = job
    lock_held, release = Event(), Event()

    def pause_claim(_session):
        lock_held.set()
        assert release.wait(15)

    @contextmanager
    def gated_session():
        with sessions() as db:
            if current_thread().name.startswith("claim") and not lock_held.is_set():
                event.listen(db, "before_commit", pause_claim, once=True)
            yield db

    monkeypatch.setattr(reports, "get_session", gated_session)
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="claim") as pool:
        winner = pool.submit(reports.process_report, root)
        try:
            assert lock_held.wait(10)
            assert not reports.process_report(root)
        finally:
            release.set()
        assert winner.result(timeout=15)
    check_published(sessions, case_id, report_id, root, 1)


@pytest.mark.skipif(not os.getenv("TEST_REPORT_REDIS_URL"), reason="Requires isolated Redis")
def test_real_celery_publishes_queued_report(job):
    from celery import Celery

    sessions, case_id, report_id, root, env = job
    broker = os.environ["TEST_REPORT_REDIS_URL"]
    queue = f"synthetic-report-{uuid4().hex}"
    command = [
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
    with subprocess.Popen(command, env={**env, "REDIS_URL": broker}) as worker:
        try:
            with Celery(broker=broker) as sender:
                sender.send_task("case_reports.poll", queue=queue, ignore_result=True)
            deadline = monotonic() + 25
            while True:
                with sessions() as db:
                    if db.get_one(CaseReport, report_id).state == "available":
                        break
                assert worker.poll() is None and monotonic() < deadline
                sleep(0.1)
            check_published(sessions, case_id, report_id, root, 1)
        finally:
            if worker.poll() is None:
                worker.terminate()
                try:
                    worker.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    worker.wait(timeout=10)


def test_expired_last_claim_records_terminal_failure(job):
    sessions, case_id, report_id, root, _ = job
    with sessions.begin() as db:
        report = db.get_one(CaseReport, report_id)
        report.state, report.lease, report.attempts = (
            "generating",
            uuid4().hex,
            reports.MAX_ATTEMPTS,
        )
    assert reports.process_report(root)
    assert not reports.process_report(root)
    check_unavailable(sessions, case_id, report_id, root)
    with sessions() as db:
        report = db.get_one(CaseReport, report_id)
        assert report.state == "failed" and report.lease is None
        assert report.diagnostic == "attempts_exhausted"
        events = db.scalars(
            select(AuditEvent).where(AuditEvent.action == "case.report_failed")
        ).all()
        assert len(events) == 1 and events[0].new_value["report_id"] == report_id


@pytest.mark.parametrize("stage", ["mkdir", "write", "publish", "posix_permissions"])
def test_storage_failure_is_bounded_and_report_is_recoverable(job, monkeypatch, stage):
    sessions, case_id, report_id, root, env = job
    directory = root / "reports"
    if stage == "posix_permissions":
        if os.name != "posix" or os.geteuid() == 0:
            pytest.skip("Requires an unprivileged POSIX process")
        directory.mkdir(parents=True)
        directory.chmod(0o500)
        assert not os.access(directory, os.W_OK)
    if stage == "mkdir":
        root.write_bytes(b"synthetic volume unavailable")

    def deny(*args, **kwargs):
        raise PermissionError("Synthetic sensitive message that must not be stored")

    try:
        with monkeypatch.context() as fault:
            if stage == "write":
                fault.setattr(reports, "render", deny)
            elif stage == "publish":
                fault.setattr(reports.os, "replace", deny)
            for attempt in range(1, reports.MAX_ATTEMPTS + 1):
                started = datetime.now(UTC)
                assert reports.process_report(root)
                with sessions() as db:
                    report = db.get_one(CaseReport, report_id)
                    assert report.attempts == attempt and report.lease is None
                    assert report.state == (
                        "pending" if attempt < reports.MAX_ATTEMPTS else "failed"
                    )
                    assert report.available_at >= started + timedelta(minutes=1)
                    assert report.diagnostic in {
                        "PermissionError",
                        "NotADirectoryError",
                        "FileExistsError",
                    }
                    assert report.storage_key is None
                assert not reports.process_report(root)
                check_unavailable(sessions, case_id, report_id, root)
                make_due(sessions, report_id)
    finally:
        if stage == "posix_permissions":
            directory.chmod(0o700)
        elif stage == "mkdir":
            root.unlink()
    assert not reports.process_report(root)
    with sessions() as db:
        failures = db.scalars(
            select(AuditEvent)
            .where(AuditEvent.action.in_(("case.report_attempt_failed", "case.report_failed")))
            .order_by(AuditEvent.id)
        ).all()
        assert [
            (event.action, event.new_value["attempt"], event.new_value["state"])
            for event in failures
        ] == [
            ("case.report_attempt_failed", 1, "pending"),
            ("case.report_attempt_failed", 2, "pending"),
            ("case.report_failed", 3, "failed"),
        ]
    result = run_cli(env, str(report_id))
    assert result.returncode == 0, result.stderr
    replacement = int(result.stdout.removeprefix("Queued report "))
    assert reports.process_report(root)
    check_published(sessions, case_id, replacement, root, 1)


def test_temporary_word_failure_is_atomic_and_can_recover(job, monkeypatch):
    sessions, case_id, report_id, root, _ = job
    record = reports.record_event

    def deny(*args):
        raise OSError("Synthetic temporary rendering failure")

    def rollback(db, event):
        record(db, event)
        raise RuntimeError("Synthetic audit failure")

    with monkeypatch.context() as fault:
        fault.setattr(reports, "render", deny)
        fault.setattr(reports, "record_event", rollback)
        with pytest.raises(RuntimeError, match="Synthetic audit failure"):
            reports.process_report(root)
    with sessions() as db:
        report = db.get_one(CaseReport, report_id)
        assert report.state == "generating" and report.attempts == 1 and report.lease
        assert (
            db.scalar(
                select(AuditEvent.id).where(
                    AuditEvent.action.in_(("case.report_attempt_failed", "case.report_failed"))
                )
            )
            is None
        )
    make_due(sessions, report_id)
    with monkeypatch.context() as fault:
        fault.setattr(reports, "render", deny)
        assert reports.process_report(root)
    make_due(sessions, report_id)
    assert reports.process_report(root)
    check_published(sessions, case_id, report_id, root, 3)
    with sessions() as db:
        findings = db.execute(
            select(AuditEvent.action, AuditEvent.new_value)
            .where(
                AuditEvent.action.in_(
                    (
                        "case.report_attempt_failed",
                        "case.report_failed",
                        "case.report_generated",
                        "case.report_requeued",
                    )
                )
            )
            .order_by(AuditEvent.id)
        ).all()
        assert [(action, detail["attempt"]) for action, detail in findings] == [
            ("case.report_attempt_failed", 2),
            ("case.report_generated", 3),
        ]


def run_cli(env, argument):
    return subprocess.run(
        [sys.executable, "-m", "app.requeue_case_report", argument],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )


@pytest.mark.parametrize("damage", ["missing", "corrupt"])
def test_requeue_cli_serializes_recovery_and_preserves_history(job, damage):
    from app.models import Article, Case

    sessions, case_id, report_id, root, env = job
    for argument, message in (("bad", "invalid int value"), ("9999999", "Report not found")):
        result = run_cli(env, argument)
        assert result.returncode == 2 and message in result.stderr
    with sessions.begin() as db:
        report = db.get_one(CaseReport, report_id)
        report.state, report.lease = "generating", uuid4().hex
        report.available_at = datetime.now(UTC) + timedelta(minutes=5)
    busy = run_cli(env, str(report_id))
    assert busy.returncode == 2 and "already has pending work" in busy.stderr
    make_due(sessions, report_id)
    assert reports.process_report(root)
    storage_key = check_published(sessions, case_id, report_id, root, 1)
    intact = run_cli(env, str(report_id))
    assert intact.returncode == 2 and "published artifact is intact" in intact.stderr
    path = root / "reports" / storage_key
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(b"synthetic damage")
    check_unavailable(sessions, case_id, report_id, root)
    with sessions.begin() as db:
        report = db.get_one(CaseReport, report_id)
        metadata = (report.storage_key, report.sha256, report.size, report.template_digest)
        db.get_one(Article, db.get_one(Case, case_id).article_id).title = "Later live title"

    name = f"b2-requeue-{uuid4().hex}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        with sessions.begin() as blocker:
            blocker.scalar(
                select(CaseReport.id).where(CaseReport.id == report_id).with_for_update()
            )
            results = [
                pool.submit(run_cli, {**env, "PGAPPNAME": name}, str(report_id)) for _ in range(2)
            ]
            deadline = monotonic() + 10
            while True:
                # Use a fresh observer transaction because pg_stat_activity snapshots are cached.
                with sessions() as observer:
                    waiting = observer.scalar(
                        text("""
                        SELECT count(*) FROM pg_stat_activity WHERE application_name = :name
                        AND cardinality(pg_blocking_pids(pid)) > 0
                    """),
                        {"name": name},
                    )
                if waiting == 2:
                    break
                assert monotonic() < deadline, (
                    "Expected both CLI sessions to wait for the lease row"
                )
                sleep(0.02)
        success, denied = sorted(
            (result.result(timeout=15) for result in results), key=lambda r: r.returncode
        )
    assert success.returncode == 0, success.stderr
    assert denied.returncode == 2 and "Recover the latest artifact" in denied.stderr
    replacement = int(success.stdout.removeprefix("Queued report "))
    repeated = run_cli(env, str(replacement))
    assert repeated.returncode == 2 and "already has pending work" in repeated.stderr
    with sessions() as db:
        old = db.get_one(CaseReport, report_id)
        new = db.get_one(CaseReport, replacement)
        assert old.state == "unavailable"
        assert (old.storage_key, old.sha256, old.size, old.template_digest) == metadata
        assert new.case_id == old.case_id == case_id and new.version == 2
        assert (
            new.template_version == old.template_version
            and new.template_digest == old.template_digest
        )
        events = db.scalars(
            select(AuditEvent).where(AuditEvent.action == "case.report_requeued")
        ).all()
        assert len(events) == 1
        assert events[0].new_value == {"previous_report_id": report_id, "report_id": replacement}
    assert reports.process_report(root)
    with sessions() as db:
        new = db.get_one(CaseReport, replacement)
        assert new.state == "available" and new.storage_key != storage_key
        assert any(
            "Synthetic approved citation" in p.text
            for p in Document(root / "reports" / new.storage_key).paragraphs
        )
        assert db.scalar(select(func.count()).select_from(ClinicalDecision)) == 1
    if damage == "corrupt":
        assert path.read_bytes() == b"synthetic damage"
    else:
        assert not path.exists()
