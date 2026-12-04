"""Celery worker and beat (same image as the backend). The state of a run lives in PostgreSQL,
so there is no result backend."""

from celery import Celery
from celery.signals import worker_ready

from app.config import BrokerSettings, Settings
from app.db import get_session
from app.extraction import extract_article
from app.models import SearchRun
from app.ocr import DoclingClient
from app.search_runs import (
    RunAlreadyActive,
    close_run,
    create_run,
    expire_stale_runs,
    open_run,
    scheduled_run_due,
)

SCHEDULE_CHECK_SECONDS = 3600
# A long scan outlasts the one hour of the other tasks. The soft limit raises inside the task, so
# the failure is recorded; the hard limit kills the process and records nothing.
# shortcut: fixed limits, measure long scans and revisit when extraction runs by itself (T14).
EXTRACTION_SOFT_LIMIT_SECONDS = 6 * 3600

celery_app = Celery("literature_monitoring")
celery_app.conf.update(
    broker_url=BrokerSettings().redis_url,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"socket_connect_timeout": 3},
    task_publish_retry_policy={"max_retries": 1},
    task_ignore_result=True,
    task_time_limit=3600,
    timezone="UTC",
    beat_schedule={
        "check-search-schedule": {
            "task": "search.check_schedule",
            "schedule": SCHEDULE_CHECK_SECONDS,
        }
    },
)


def search(run: SearchRun) -> dict[str, int]:
    """Placeholder job: no source is consulted yet. T14 plugs the agent graph in here."""
    return {"sources": 0, "articles": 0}


@celery_app.task(name="search.run")
def run_search(run_id: int) -> None:
    with get_session() as db:
        run = open_run(db, run_id)
        if run is None:
            return  # already closed, e.g. expired before the job was picked up
        try:
            counts = search(run)
        except Exception as error:
            db.rollback()
            _fail(run_id, f"Job failed: {type(error).__name__}")
            raise
        close_run(db, run, "succeeded", counts)
        db.commit()


def _fail(run_id: int, reason: str) -> None:
    with get_session() as db:
        if run := open_run(db, run_id):
            close_run(db, run, "failed", reason=reason)
            db.commit()


def enqueue(run_id: int) -> None:
    """Queue a committed run; if the broker is unreachable the run is closed as failed."""
    try:
        run_search.delay(run_id)
    except Exception:
        _fail(run_id, "The job could not be queued")
        raise


@celery_app.task(
    name="article.extract_text",
    soft_time_limit=EXTRACTION_SOFT_LIMIT_SECONDS,
    time_limit=EXTRACTION_SOFT_LIMIT_SECONDS + 300,
)
def extract_text(article_id: int, search_run_id: int | None = None) -> None:
    """The worker runs one task at a time, so docling gets one document at a time."""
    settings = Settings()
    with get_session() as db:
        extract_article(
            db, article_id, settings.storage_path, DoclingClient(settings.ocr_url), search_run_id
        )


@celery_app.task(name="search.check_schedule")
def check_schedule() -> None:
    with get_session() as db:
        expire_stale_runs(db)
        run_id = None
        if scheduled_run_due(db):
            try:
                run_id = create_run(db, "scheduled", None).id
            except RunAlreadyActive:
                pass  # tried again at the next check
        db.commit()
    if run_id is not None:
        enqueue(run_id)


@worker_ready.connect
def _check_at_startup(**_: object) -> None:
    # Developer machines are often up for less than one interval.
    check_schedule.delay()
