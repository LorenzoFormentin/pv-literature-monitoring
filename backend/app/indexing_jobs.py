"""The transactional side of the indexing queue. The worker polls committed jobs."""

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import CaseDedupJob, IndexingJob


def enqueue_indexing(
    db: Session,
    *,
    article_id: int | None = None,
    case_id: int | None = None,
    search_run_id: int | None = None,
) -> None:
    db.execute(
        insert(IndexingJob)
        .values(article_id=article_id, case_id=case_id, search_run_id=search_run_id)
        .on_conflict_do_nothing(index_elements=["case_id" if case_id is not None else "article_id"])
    )


def enqueue_case_comparison(
    db: Session, case_id: int, search_run_id: int | None, revision: str | None = None
) -> None:
    statement = insert(CaseDedupJob).values(
        case_id=case_id, search_run_id=search_run_id, revision=revision
    )
    if revision is None:
        statement = statement.on_conflict_do_nothing(index_elements=["case_id"])
    else:
        statement = statement.on_conflict_do_update(
            index_elements=["case_id"],
            set_={
                "revision": revision,
                "attempts": 0,
                "available_at": func.now(),
                "completed_at": None,
                "coverage": CaseDedupJob.coverage.op("-")("continuation"),
                "pending_case_ids": [],
                "lease": None,
                "outcome": "deferred",
            },
        )
    db.execute(statement)
