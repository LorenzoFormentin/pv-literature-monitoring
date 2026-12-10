"""Celery worker and beat (same image as the backend). The state of a run lives in PostgreSQL,
so there is no result backend."""

import logging

from celery import Celery
from celery.signals import worker_init, worker_ready
from sqlalchemy import NullPool, create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from agent.article_dedup import fingerprint, load_policy
from agent.article_similarity import process_comparison
from agent.azure import azure_embeddings, azure_llm
from agent.case_dedup import process_comparison as process_case_comparison
from agent.case_duplicate_explanation import process_explanation
from agent.case_similarity import load_policy as load_case_policy
from agent.deps import Deps
from agent.graph import process_article, resume_duplicate_review
from agent.indexing import HARD_LIMIT_SECONDS, SOFT_LIMIT_SECONDS, process_next
from agent.search import finish_search, start_search
from app.activity_export_work import poll as poll_activity_work
from app.case_reports import process_report
from app.config import BrokerSettings, Settings
from app.db import get_session
from app.extraction import extract_article
from app.models import Product
from app.notification_work import consume_one, repair_batch
from app.ocr import DoclingClient
from app.qdrant_client import QdrantClient
from app.scraper_client import ScraperClient
from app.search_runs import (
    RunAlreadyActive,
    close_interrupted_runs,
    close_run,
    create_run,
    expire_stale_runs,
    open_run,
    scheduled_run_due,
)
from app.support_work import poll as poll_support_work

logger = logging.getLogger(__name__)

SCHEDULE_CHECK_SECONDS = 3600
# A long scan outlasts the one hour of the other tasks. The soft limit raises inside the task, so
# the failure is recorded; the hard limit kills the process and records nothing.
# shortcut: fixed limits, no long scan measured on a real source yet; revisit after the first one.
EXTRACTION_SOFT_LIMIT_SECONDS = 6 * 3600
# Discovery asks one page at a time, 2 seconds apart: below the hour of the hard limit.
SEARCH_SOFT_LIMIT_SECONDS = 3000
# A task reserved behind a long one is not acknowledged yet: Redis must not hand it out again.
VISIBILITY_TIMEOUT_SECONDS = 12 * 3600

celery_app = Celery("literature_monitoring")
celery_app.conf.update(
    broker_url=BrokerSettings().redis_url,
    broker_connection_retry_on_startup=True,
    broker_transport_options={
        "socket_connect_timeout": 3,
        "visibility_timeout": VISIBILITY_TIMEOUT_SECONDS,
    },
    worker_prefetch_multiplier=1,
    task_publish_retry_policy={"max_retries": 1},
    task_ignore_result=True,
    task_time_limit=3600,
    timezone="UTC",
    beat_schedule={
        **(
            {
                "poll-support-tickets": {
                    "task": "support_tickets.poll",
                    "schedule": 15,
                    "options": {"expires": 15},
                },
            }
            if BrokerSettings().support_enabled
            else {}
        ),
        "check-search-schedule": {
            "task": "search.check_schedule",
            "schedule": SCHEDULE_CHECK_SECONDS,
        },
        "poll-article-dedup-jobs": {
            "task": "article_dedup.poll",
            "schedule": 15,
            "options": {"expires": 15},
        },
        "poll-case-dedup-jobs": {
            "task": "case_dedup.poll",
            "schedule": 15,
            "options": {"expires": 15},
        },
        "poll-case-explanation-jobs": {
            "task": "case_dedup.explain",
            "schedule": 15,
            "options": {"expires": 15},
        },
        "poll-indexing-jobs": {
            "task": "indexing.poll",
            "schedule": 15,
            "options": {"expires": 15},
        },
        "poll-duplicate-resume": {
            "task": "duplicates.resume",
            "schedule": 15,
            "options": {"expires": 15},
        },
        "poll-case-reports": {
            "task": "case_reports.poll",
            "schedule": 15,
            "options": {"expires": 15},
        },
        "poll-activity-exports": {
            "task": "activity_exports.poll",
            "schedule": 20,
            "options": {"expires": 20},
        },
        "poll-notifications": {
            "task": "notifications.poll",
            "schedule": 15,
            "options": {"expires": 15},
        },
        "repair-notifications": {
            "task": "notifications.repair",
            "schedule": 60,
            "options": {"expires": 60},
        },
    },
)


@celery_app.task(name="support_tickets.poll", time_limit=15)
def poll_support_tickets() -> None:
    try:
        poll_support_work(Settings())
    except SQLAlchemyError:
        # Database exceptions can include a failing row, even with hidden bind parameters.
        logger.error("Support poll could not complete its database transaction")


@celery_app.task(name="case_reports.poll", soft_time_limit=60, time_limit=90)
def poll_case_reports() -> None:
    process_report(Settings().storage_path)


@celery_app.task(name="activity_exports.poll", soft_time_limit=45, time_limit=60)
def poll_activity_exports() -> None:
    poll_activity_work(Settings())


@celery_app.task(name="notifications.poll", soft_time_limit=10, time_limit=14)
def poll_notifications() -> None:
    for _ in range(10):
        with get_session() as db:
            if not consume_one(db):
                return
            db.commit()


@celery_app.task(name="notifications.repair", soft_time_limit=20, time_limit=30)
def repair_notifications() -> None:
    with get_session() as db:
        scanned = repair_batch(db)
        db.commit()
    logger.debug("Notification repair observed %s cases", scanned)


def _deps() -> Deps:
    settings = Settings()
    return Deps(
        get_session,
        ScraperClient(settings.scraper_url),
        DoclingClient(settings.ocr_url),
        settings.storage_path,
        azure_llm(settings),
        settings.screening_enabled,
        settings.extraction_enabled,
        settings.indexing_enabled,
        clinical_review_enabled=True,
    )


@celery_app.task(
    name="search.run",
    soft_time_limit=SEARCH_SOFT_LIMIT_SECONDS,
    time_limit=SEARCH_SOFT_LIMIT_SECONDS + 300,
)
def run_search(run_id: int) -> None:
    """Discover, then one task per article and a last one that closes the run. The queue is first
    in, first out and the worker runs one task at a time, so the last one runs last (ADR 0013)."""
    try:
        articles = start_search(_deps(), run_id)
        if articles is None:
            return
        for article_id, pdf_url in articles:
            process.delay(article_id, run_id, pdf_url)
        finish.delay(run_id)
    except Exception as error:
        _fail(run_id, f"Job failed: {type(error).__name__}")
        raise


@celery_app.task(
    name="article.process",
    soft_time_limit=EXTRACTION_SOFT_LIMIT_SECONDS,
    time_limit=EXTRACTION_SOFT_LIMIT_SECONDS + 300,
)
def process(article_id: int, search_run_id: int, pdf_url: str | None = None) -> None:
    process_article(_deps(), article_id, search_run_id, pdf_url)


@celery_app.task(name="search.finish")
def finish(run_id: int) -> None:
    finish_search(_deps(), run_id)


@celery_app.task(name="duplicates.resume", soft_time_limit=45, time_limit=60)
def poll_duplicate_resume() -> None:
    resume_duplicate_review(_deps())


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


def embedding_space(settings: Settings, revision: str) -> str:
    return fingerprint(
        [
            settings.azure_openai_embedding_endpoint or settings.azure_openai_endpoint,
            settings.azure_openai_embedding_deployment,
            revision,
        ]
    )


@celery_app.task(
    name="indexing.poll", soft_time_limit=SOFT_LIMIT_SECONDS, time_limit=HARD_LIMIT_SECONDS
)
def poll_indexing() -> None:
    settings = Settings()
    if settings.indexing_enabled:
        process_next(
            get_session,
            azure_embeddings(settings),
            QdrantClient(settings.qdrant_url, settings.embedding_dimensions),
            embedding_space(settings, settings.article_embedding_space_version),
            embedding_space(settings, settings.case_embedding_space_version),
        )


@celery_app.task(
    name="article_dedup.poll", soft_time_limit=SOFT_LIMIT_SECONDS, time_limit=HARD_LIMIT_SECONDS
)
def poll_article_dedup() -> None:
    settings = Settings()
    if settings.indexing_enabled:
        process_comparison(
            get_session,
            QdrantClient(settings.qdrant_url, settings.embedding_dimensions),
            load_policy(),
        )


@celery_app.task(
    name="case_dedup.poll", soft_time_limit=SOFT_LIMIT_SECONDS, time_limit=HARD_LIMIT_SECONDS
)
def poll_case_dedup() -> None:
    settings = Settings()
    if settings.indexing_enabled:
        process_case_comparison(
            get_session,
            QdrantClient(settings.qdrant_url, settings.embedding_dimensions),
            load_case_policy(),
            embedding_space(settings, settings.case_embedding_space_version),
            azure_embeddings(settings),  # T32 field similarity of new pairs (ADR 0032)
        )


@celery_app.task(
    name="case_dedup.explain", soft_time_limit=SOFT_LIMIT_SECONDS, time_limit=HARD_LIMIT_SECONDS
)
def poll_case_explanation() -> None:
    settings = Settings()
    if settings.case_explanation_enabled and settings.azure_openai_llm_deployment:
        process_explanation(get_session, azure_llm(settings))


@celery_app.task(name="search.check_schedule")
def check_schedule() -> None:
    with get_session() as db:
        expire_stale_runs(db)
        run_id = None
        due = scheduled_run_due(db)
        if due and db.scalar(select(Product.id).limit(1)) is None:
            # No run and no audit event: it would fail, and be tried again every hour (ADR 0013).
            logger.warning("Scheduled search not started: no monitored products are configured")
        elif due:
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


@worker_init.connect
def _close_interrupted_at_startup(**_: object) -> None:
    """Before any task is taken. Its own connection: the cached engine must not cross the fork."""
    engine = create_engine(
        Settings().database_url, poolclass=NullPool, connect_args={"connect_timeout": 3}
    )
    try:
        with Session(engine) as db:
            close_interrupted_runs(db)
            db.commit()
    except Exception as error:  # the worker still starts; the stale rule closes them later
        logger.error("Could not close interrupted searches: %s", type(error).__name__)
    finally:
        engine.dispose()
