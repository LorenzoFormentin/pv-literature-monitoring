"""Index committed records without resuming their LangGraph thread."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from celery.exceptions import SoftTimeLimitExceeded
from pydantic import JsonValue
from sqlalchemy import select
from sqlalchemy.orm import Session

from agent.providers import EmbeddingProvider, LLMError
from app.audit import AgentDetails, Event, record_event
from app.indexing_jobs import enqueue_indexing
from app.models import Article, Case, CaseField, CaseSchema, IndexingJob
from app.qdrant_client import Collection, QdrantClient, QdrantError

MAX_ATTEMPTS = 3
SOFT_LIMIT_SECONDS = 540
HARD_LIMIT_SECONDS = 570
LEASE = timedelta(minutes=10)  # Longer than the hard task limit.
RETRY_DELAY = timedelta(minutes=1)
CASE_FIELDS = (
    ("active_substance", "Active substance"),
    ("reported_term", "Reported event"),
    ("patient_age", "Age"),
    ("patient_sex", "Sex"),
)


def article_document(article: Article) -> tuple[str, dict[str, JsonValue]]:
    abstract = (article.abstract or "").strip()
    return "\n\n".join(filter(None, (article.title.strip(), abstract))), {
        "article_id": article.id,
        "source_id": article.source_id,
        "publication_date": article.publication_date.isoformat()
        if article.publication_date
        else None,
        "publication_year": article.publication_year,
        "has_abstract": bool(abstract),
    }


def case_document(db: Session, case: Case) -> tuple[str, dict[str, JsonValue]]:
    fields = db.execute(
        select(CaseSchema.field_key, CaseField.operator_value, CaseField.ai_value)
        .join(CaseField, CaseField.field_id == CaseSchema.id)
        .where(
            CaseField.case_id == case.id, CaseSchema.field_key.in_([key for key, _ in CASE_FIELDS])
        )
    )
    values: dict[str, str] = {}
    for key, edited, extracted in fields:
        value = edited if edited is not None else extracted
        if isinstance(value, str) and value.strip():
            values[key] = " ".join(value.split())
    summary = "\n".join(f"{label}: {values[key]}" for key, label in CASE_FIELDS if key in values)
    return summary, {
        "case_id": case.id,
        "article_id": case.article_id,
        "active_substance": values.get("active_substance"),
        "reported_term": values.get("reported_term"),
        "patient_age": values.get("patient_age"),
        "patient_sex": values.get("patient_sex"),
        "status": case.status,
    }


def process_next(
    session: Callable[[], AbstractContextManager[Session]],
    embeddings: EmbeddingProvider,
    qdrant: QdrantClient,
) -> bool:
    """Claim one job durably before remote I/O, including attempts interrupted by a hard kill."""
    now = datetime.now(UTC)
    lease_until = now + LEASE
    with session() as db:
        job = db.scalar(
            select(IndexingJob)
            .where(
                IndexingJob.completed_at.is_(None),
                IndexingJob.available_at <= now,
                IndexingJob.attempts < MAX_ATTEMPTS,
            )
            .order_by(IndexingJob.available_at, IndexingJob.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return False
        job_id = job.id
        job.attempts += 1
        job.available_at = lease_until
        job.last_error = "attempt_interrupted"  # Replaced when the attempt returns.
        db.commit()

    with session() as db:
        job = db.scalar(
            select(IndexingJob)
            .where(IndexingJob.id == job_id, IndexingJob.available_at == lease_until)
            .with_for_update()
        )
        if job is not None:
            _index_job(db, job, embeddings, qdrant)
            db.commit()
    return True


def _index_job(
    db: Session, job: IndexingJob, embeddings: EmbeddingProvider, qdrant: QdrantClient
) -> None:
    collection: Collection
    if job.case_id is not None:
        case = db.get_one(Case, job.case_id)
        article_id, record_id = case.article_id, case.id
        collection = "cases"
        description, payload = case_document(db, case)
    else:
        article = db.get_one(Article, job.article_id)
        article_id = record_id = article.id
        collection = "articles"
        description, payload = article_document(article)

    model, reason = None, None
    try:
        if not description:
            raise QdrantError("no_embedding_input")
        result = embeddings.embed([description])
        model = result.model
        if len(result.vectors) != 1:
            raise QdrantError("invalid_vector_count")
        qdrant.upsert(collection, record_id, result.vectors[0], payload)
    except LLMError as error:
        reason = error.outcome.value
    except QdrantError as error:
        reason = str(error)
    except SoftTimeLimitExceeded:
        reason = "time_limit"

    now = datetime.now(UTC)
    if reason is None:
        job.completed_at = now
    else:
        job.available_at = now + RETRY_DELAY
    job.last_error = reason
    record_event(
        db,
        Event(
            actor_type="agent" if job.search_run_id is not None else "system",
            action=f"{collection.removesuffix('s')}.{'index_failed' if reason else 'indexed'}",
            article_id=article_id,
            case_id=job.case_id,
            search_run_id=job.search_run_id,
            reason=reason,
            agent_details=AgentDetails(model=model, outcome="failed" if reason else "succeeded"),
        ),
    )


def requeue_record(db: Session, collection: Collection, record_id: int, storage: Path) -> None:
    """Reset one existing record, including legacy records with no job yet. Caller commits."""
    if collection == "articles":
        article = db.get(Article, record_id)
        if article is None or not (storage / "extracted" / f"{record_id}.json").is_file():
            raise ValueError("An existing article with extracted text is required")
        enqueue_indexing(db, article_id=record_id)
        target = IndexingJob.article_id
        article_id, case_id = record_id, None
    else:
        case = db.get(Case, record_id)
        if case is None:
            raise ValueError("An existing case is required")
        enqueue_indexing(db, case_id=record_id)
        target = IndexingJob.case_id
        article_id, case_id = case.article_id, record_id
    job = db.scalars(select(IndexingJob).where(target == record_id).with_for_update()).one()
    job.attempts = 0
    job.available_at = datetime.now(UTC)
    job.completed_at = None
    job.last_error = None

    record_event(
        db,
        Event(
            actor_type="system",
            action="case.index_requeued" if case_id is not None else "article.index_requeued",
            article_id=article_id,
            case_id=case_id,
        ),
    )
