"""Index committed records without resuming their LangGraph thread."""

import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from celery.exceptions import SoftTimeLimitExceeded
from pydantic import JsonValue
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agent.providers import EmbeddingProvider, LLMError
from app.audit import AgentDetails, Event, record_event
from app.indexing_jobs import enqueue_case_comparison, enqueue_indexing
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


def case_document(db: Session, case: Case) -> tuple[str, dict[str, JsonValue], str]:
    fields = db.execute(
        select(CaseSchema.field_key, CaseField.operator_value, CaseField.ai_value)
        .join(CaseField, CaseField.field_id == CaseSchema.id)
        .where(
            CaseField.case_id == case.id, CaseSchema.field_key.in_([key for key, _ in CASE_FIELDS])
        )
    )
    values = {key: edited if edited is not None else extracted for key, edited, extracted in fields}
    summary, payload = case_document_values(case.id, case.article_id, case.status, values)
    return summary, payload, case_preprocessing(values.get("active_substance"))


def case_preprocessing(active_substance: object) -> str:
    if (
        isinstance(active_substance, list)
        and active_substance
        and all(isinstance(item, str) and item.strip() for item in active_substance)
    ):
        return "case-document-v2"
    return "case-document-v1"


def case_document_values(
    case_id: int, article_id: int, status: str, fields: dict
) -> tuple[str, dict[str, JsonValue]]:
    values: dict[str, str] = {}
    for key, _ in CASE_FIELDS:
        value = fields.get(key)
        if isinstance(value, str) and value.strip():
            values[key] = " ".join(value.split())
        elif key == "active_substance" and case_preprocessing(value) == "case-document-v2":
            items = sorted({" ".join(item.split()) for item in value})
            values[key] = json.dumps(items, ensure_ascii=False)
    summary = "\n".join(f"{label}: {values[key]}" for key, label in CASE_FIELDS if key in values)
    return summary, {
        "case_id": case_id,
        "article_id": article_id,
        "active_substance": values.get("active_substance"),
        "reported_term": values.get("reported_term"),
        "patient_age": values.get("patient_age"),
        "patient_sex": values.get("patient_sex"),
        "status": status,
    }


def process_next(
    session: Callable[[], AbstractContextManager[Session]],
    embeddings: EmbeddingProvider,
    qdrant: QdrantClient,
    vector_space: str = "unspecified",
    case_vector_space: str | None = None,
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
        job = db.get_one(IndexingJob, job_id)
        case_id, run_id = job.case_id, job.search_run_id
        collection: Collection
        has_title = False
        if job.case_id is not None:
            case = db.get_one(Case, job.case_id)
            article_id, record_id = case.article_id, case.id
            collection = "cases"
            description, payload, preprocessing = case_document(db, case)
        else:
            article = db.get_one(Article, job.article_id)
            article_id = record_id = article.id
            collection = "articles"
            description, payload = article_document(article)
            has_title = bool(article.title.strip())

    model, reason, profile = None, None, None
    try:
        if not description or (collection == "articles" and not has_title):
            raise QdrantError("no_embedding_input")
        result = embeddings.embed([description])
        model = result.model
        if len(result.vectors) != 1:
            raise QdrantError("invalid_vector_count")
        if collection == "articles":
            profile = {
                "version": "article-index-v1",
                "space": vector_space,
                "model": model,
                "dimensions": qdrant.dimensions,
                "preprocessing": "article-document-v1",
                "composition": "title_abstract" if payload["has_abstract"] else "title",
                "revision": uuid4().hex,
                "input_hash": sha256(description.encode()).hexdigest(),
            }
        else:
            profile = {
                "version": "case-index-v1",
                "space": case_vector_space or vector_space,
                "model": model,
                "dimensions": qdrant.dimensions,
                "preprocessing": preprocessing,
                "revision": uuid4().hex,
                "input_hash": sha256(description.encode()).hexdigest(),
            }
        payload["vector_revision"] = profile["revision"]
        if collection == "cases":
            with session() as db:
                current = db.get_one(Case, record_id)
                current_description, _, current_preprocessing = case_document(db, current)
                owns_lease = (
                    db.scalar(
                        select(IndexingJob.id).where(
                            IndexingJob.id == job_id,
                            IndexingJob.available_at == lease_until,
                            IndexingJob.available_at > func.clock_timestamp(),
                        )
                    )
                    is not None
                )
            if not owns_lease:
                return True
            if (current_description, current_preprocessing) != (description, preprocessing):
                raise QdrantError("case_input_changed")
        qdrant.upsert(collection, record_id, result.vectors[0], payload)
    except LLMError as error:
        reason = error.outcome.value
    except QdrantError as error:
        reason = str(error)
    except SoftTimeLimitExceeded:
        reason = "time_limit"

    with session() as db:
        job = db.scalar(
            select(IndexingJob)
            .where(IndexingJob.id == job_id, IndexingJob.available_at == lease_until)
            .with_for_update()
        )
        if job is not None:
            now = datetime.now(UTC)
            if case_id is not None:
                if job.available_at <= now:
                    return True
                if reason is None:
                    current_description, _, current_preprocessing = case_document(
                        db, db.get_one(Case, case_id)
                    )
                    if (current_description, current_preprocessing) != (description, preprocessing):
                        reason = "case_input_changed"
            if reason is None:
                job.completed_at = now
                job.vector_profile = profile
                if case_id is not None:
                    enqueue_case_comparison(db, case_id, run_id, profile["revision"])
            else:
                job.available_at = now + RETRY_DELAY
            job.last_error = reason
            suffix = "index_failed" if reason else "indexed"
            record_event(
                db,
                Event(
                    actor_type="agent" if run_id is not None else "system",
                    action=f"{collection.removesuffix('s')}.{suffix}",
                    article_id=article_id,
                    case_id=case_id,
                    search_run_id=run_id,
                    reason=reason,
                    agent_details=AgentDetails(
                        model=model, outcome="failed" if reason else "succeeded"
                    ),
                ),
            )
            db.commit()
    return True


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
    now = datetime.now(UTC)
    if job.last_error == "attempt_interrupted" and job.available_at > now:
        raise ValueError("The indexing attempt is reserved; requeue after its lease expires")
    job.attempts = 0
    job.available_at = now
    job.completed_at = None
    job.vector_profile = None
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
