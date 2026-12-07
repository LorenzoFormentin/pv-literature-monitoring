"""The transactional side of the indexing queue. The worker polls committed jobs."""

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import IndexingJob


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
