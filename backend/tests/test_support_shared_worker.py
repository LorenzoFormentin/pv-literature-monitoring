"""Opt-in timing with populated domain queues on one actual Celery consumer."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from time import monotonic
from uuid import uuid4

import pytest
from celery.contrib.testing.worker import start_worker
from celery.signals import task_postrun, task_prerun
from fakes import FakeEmbeddings
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from test_postgres import new_case
from test_support_deadline import slow_smtp
from test_support_tickets import body, configuration

from agent.article_dedup import Policy, Thresholds
from app import db as database
from app import notification_work
from app.activity_export_requests import ExportScope
from app.activity_export_requests import submit as enqueue_export
from app.clinical_decisions import Approval, approve_case
from app.indexing_jobs import enqueue_indexing
from app.models import (
    ActivityExportArtifact,
    ArticleDedupJob,
    CaseReport,
    DuplicateCandidate,
    IndexingJob,
    Notification,
    SearchRun,
    SupportTicket,
)
from app.support_routes import submit

BROKER = os.getenv("TEST_SUPPORT_BENCH_REDIS")
QDRANT = os.getenv("TEST_SUPPORT_BENCH_QDRANT")
pytestmark = pytest.mark.skipif(not BROKER or not QDRANT, reason="Requires isolated bench services")


def seed_domain_jobs(db, settings):
    assert notification_work.baseline_batch(db)
    left = new_case(db)
    right = new_case(db)
    notification_work.enqueue(db, "reconcile_case", left.id)
    for case in (left, right):
        enqueue_indexing(db, article_id=case.article_id)
        db.add(ArticleDedupJob(article_id=case.article_id, outcome="indexing_pending"))
    approved = new_case(db)
    approved.synthetic_fixture = True
    approval = Approval(
        expected_version=0,
        justification="Synthetic rationale",
        attested=True,
        citation={"title": "Synthetic approved citation"},
    )
    key = uuid4().hex
    with pytest.raises(HTTPException) as disclosure, db.begin_nested():
        approve_case(db, approved.id, "user", key, approval, settings)
    approval = approval.model_copy(
        update={"coverage_token": disclosure.value.detail["coverage_token"]}
    )
    approve_case(db, approved.id, "user", key, approval, settings)
    at = datetime.now(UTC)
    run = SearchRun(trigger="scheduled", started_at=at, finished_at=at, outcome="failed")
    db.add(run)
    db.flush()
    export, _ = enqueue_export(
        db,
        "user",
        uuid4().hex,
        ExportScope(kind="run", run_id=run.id),
        filters={},
        refresh=False,
        max_days=31,
        max_queued=20,
    )
    return left.id, approved.id, export.id


def test_slow_smtp_and_populated_shared_queue(support_engines, tmp_path, monkeypatch):
    from app import worker

    _, engine = support_engines
    url = engine.url
    settings = configuration(
        storage_path=tmp_path,
        indexing_enabled=True,
        qdrant_url=QDRANT,
        embedding_dimensions=8,
        synthetic_clinical_approval_enabled=True,
        jwt_secret="synthetic-t27-benchmark-signing-key",
    ).model_copy(
        update={
            "db_host": url.host,
            "db_port": url.port,
            "db_name": url.database,
            "db_user": url.username,
            "db_password": url.password,
        }
    )
    # Revalidate the copied database fields, including SecretStr.
    settings = type(settings).model_validate(settings.__dict__)
    monkeypatch.setattr(database, "session_factory", lambda: sessionmaker(engine))
    monkeypatch.setattr(worker, "Settings", lambda: settings)
    monkeypatch.setattr(worker, "azure_embeddings", lambda _: FakeEmbeddings())
    policy = Policy(
        version="synthetic-review",
        thresholds=Thresholds(
            title_abstract_both=0,
            mixed=0,
            title_both=0,
        ),
    )
    monkeypatch.setattr(worker, "load_policy", lambda: policy)
    monkeypatch.setattr(worker.celery_app.conf, "broker_url", BROKER)
    with Session(engine) as db:
        notification_id, approved_id, export_id = seed_domain_jobs(db, settings)
        receipt = submit(db, settings, "user", uuid4(), body())
    tasks = [
        "support_tickets.poll",
        "indexing.poll",
        "indexing.poll",
        "article_dedup.poll",
        "notifications.poll",
        "case_reports.poll",
        "activity_exports.poll",
    ]
    job_ids = [str(uuid4()) for _ in tasks]
    started = Event()
    finished = Event()
    queued, began, completed, states = {}, {}, {}, {}

    def on_begin(task_id, **kwargs):
        if task_id in job_ids:
            began[task_id] = monotonic()
        if task_id == job_ids[0]:
            started.set()

    def on_finish(task_id, state, **kwargs):
        if task_id in job_ids:
            completed[task_id] = monotonic()
            states[task_id] = state
        if task_id == job_ids[-1]:
            finished.set()

    task_prerun.connect(on_begin, weak=False)
    task_postrun.connect(on_finish, weak=False)
    try:
        queue = f"synthetic-t27-review-{uuid4().hex}"
        with (
            slow_smtp(monkeypatch, 0.9, 3) as (_, received),
            start_worker(
                worker.celery_app,
                pool="solo",
                concurrency=1,
                queues=[queue],
                perform_ping_check=False,
                shutdown_timeout=20,
            ),
        ):
            for index, (task, task_id) in enumerate(zip(tasks, job_ids, strict=True)):
                queued[task_id] = monotonic()
                worker.celery_app.send_task(task, queue=queue, task_id=task_id)
                if index == 0:
                    assert started.wait(10)
            assert finished.wait(35)
            assert received.is_set()
    finally:
        task_prerun.disconnect(on_begin)
        task_postrun.disconnect(on_finish)
    sample = [
        dict(
            task=task,
            wait_s=round(began[i] - queued[i], 3),
            work_s=round(completed[i] - began[i], 3),
            result=states[i],
        )
        for task, i in zip(tasks, job_ids, strict=True)
    ]
    print(json.dumps(sample))
    assert all(state == "SUCCESS" for state in states.values())
    assert completed[job_ids[0]] <= began[job_ids[1]]
    assert queued[job_ids[-1]] < completed[job_ids[0]]
    with Session(engine) as db:
        support = db.get_one(SupportTicket, receipt.ticket_id)
        assert (support.state, support.diagnostic) == ("uncertain", "attempt_deadline")
        indexing = db.scalars(select(IndexingJob).where(IndexingJob.article_id.is_not(None))).all()
        assert len(indexing) == 2 and all(
            row.completed_at and row.vector_profile for row in indexing
        )
        comparison = db.scalars(
            select(ArticleDedupJob).where(ArticleDedupJob.completed_at.is_not(None))
        ).first()
        assert comparison is not None
        assert db.scalar(select(DuplicateCandidate.id)) is not None
        assert db.scalar(select(Notification.id).where(Notification.case_id == notification_id))
        report = db.scalars(select(CaseReport).where(CaseReport.case_id == approved_id)).one()
        assert report.state == "available"
        assert (tmp_path / "reports" / report.storage_key).is_file()
        artifacts = db.scalars(
            select(ActivityExportArtifact).where(ActivityExportArtifact.snapshot_id == export_id)
        ).all()
        assert any(row.state == "available" for row in artifacts)
        for row in artifacts:
            if row.state == "available":
                assert (Path(tmp_path) / "activity-exports" / row.storage_key).is_file()
