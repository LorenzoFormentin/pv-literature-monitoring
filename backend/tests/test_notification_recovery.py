"""Verify restart and recovery against committed PostgreSQL work."""

import os
import subprocess
import sys
from time import monotonic, sleep
from uuid import uuid4

import pytest
from celery import Celery
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_duplicate_review import cases

from app import notification_work
from app.models import AppSetting, Notification, NotificationWork

CRASH_BEFORE_COMMIT = """
import os
import sys
from sqlalchemy import select
from app.db import get_session
from app.models import Notification
from app.notification_work import consume_one

with get_session() as db:
    assert consume_one(db)
    db.flush()
    assert db.scalar(select(Notification.id).where(Notification.case_id == int(sys.argv[1])))
    os._exit(73)
"""


@pytest.mark.skipif(not os.getenv("TEST_NOTIFICATION_REDIS_URL"), reason="Requires isolated Redis")
def test_work_survives_worker_crash_and_real_celery_publishes(engines):
    engine = engines[1]
    with Session(engine) as db:
        if db.get(AppSetting, notification_work.ACTIVATION) is None:
            while not notification_work.baseline_batch(db):
                db.flush()
        case_id = cases(db, "to_be_reviewed")[0].id
        notification_work.enqueue(db, "reconcile_case", case_id)
        db.scalar(
            select(NotificationWork).where(
                NotificationWork.kind == "reconcile_case", NotificationWork.entity_id == case_id
            )
        ).available_at = func.to_timestamp(0)
        db.commit()
    broker = os.environ["TEST_NOTIFICATION_REDIS_URL"]
    env = {
        **os.environ,
        "DB_HOST": engine.url.host,
        "DB_PORT": str(engine.url.port),
        "DB_NAME": engine.url.database,
        "DB_USER": engine.url.username,
        "DB_PASSWORD": engine.url.password,
        "REDIS_URL": broker,
    }
    notification = select(Notification.id).where(Notification.case_id == case_id)
    exited = subprocess.run(
        [sys.executable, "-c", CRASH_BEFORE_COMMIT, str(case_id)], env=env, timeout=15, check=False
    )
    assert exited.returncode == 73
    with Session(engine) as db:
        assert db.scalar(notification) is None

    queue = f"synthetic-notifications-{uuid4().hex}"
    with subprocess.Popen(
        [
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
        ],
        env=env,
    ) as worker:
        try:
            with Celery(broker=broker) as sender:
                sender.send_task("notifications.poll", queue=queue, ignore_result=True)
            deadline = monotonic() + 25
            while True:
                with Session(engine) as db:
                    if db.scalar(notification) is not None:
                        break
                assert worker.poll() is None and monotonic() < deadline
                sleep(0.1)
        finally:
            worker.kill()
            worker.wait(timeout=10)


def test_exhausted_job_is_requeued_by_cli(engines):
    engine = engines[1]
    with Session(engine) as db:
        job = NotificationWork(kind="unknown_test_kind", entity_id=0)
        db.add(job)
        db.flush()
        job_id = job.id
        db.commit()
        for _ in range(notification_work.MAX_ATTEMPTS):
            job.available_at = func.clock_timestamp()
            assert notification_work.consume_one(db)
            db.commit()
        assert job.exhausted_at is not None
    result = subprocess.run(
        [sys.executable, "-m", "app.requeue_notification", str(job_id)],
        check=False,
        timeout=15,
    )
    assert result.returncode == 0
    with Session(engine) as db:
        job = db.get_one(NotificationWork, job_id)
        assert job.exhausted_at is None and job.attempts == 0 and job.completed_at is None
        job.exhausted_at = func.clock_timestamp()
        db.commit()
