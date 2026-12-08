"""Dashboard: the numbers, the last search and the notices (plan 9.1, ticket T19, ADR 0018).

Read-only, both roles, no audit event. Only counts and source names: no patient data. The work queue
is `GET /cases` with the open statuses; the texts of the notices belong to the frontend.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from app.auth import SessionInfo, require_user
from app.case_queries import Filters, status_counts
from app.db import get_session
from app.duplicate_queries import DuplicateCounts, counts
from app.duplicate_rules import clinical_blocked
from app.models import Article, AuditEvent, Case, ClinicalDecision, Product, SearchRun, Source

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

MAX_NAMES = 10  # source names listed in a notice
Level = Literal["error", "warning", "info"]
Code = Literal[
    "search_failed",
    "search_interrupted",
    "search_in_progress",
    "sources_failed",
    "awaiting_screening",
    "awaiting_extraction",
    "screening_failed",
    "extraction_failed",
    "no_active_source",
    "no_products",
]


class Notice(BaseModel):
    code: Code
    level: Level
    count: int | None = None
    names: list[str] = []  # source names, for the sources that failed
    enabled: bool | None = None  # the stage as at the last finished search; None if unknown


class LastSearch(BaseModel):
    id: int
    trigger: Literal["scheduled", "manual"]
    started_at: datetime
    finished_at: datetime | None
    outcome: Literal["succeeded", "failed", "interrupted"] | None  # None: still running
    # From the counts written when the search ends: None while it runs.
    new_articles: int | None
    sources: int | None
    sources_failed: int | None


class DashboardInfo(BaseModel):
    to_be_reviewed: int
    to_be_reviewed_duplicates: int  # pending pairs
    duplicates: DuplicateCounts
    cases_awaiting_duplicate_review: int
    cases_excluded_duplicate: int
    in_progress: int
    approved_this_week: int = 0
    last_search: LastSearch | None
    notices: list[Notice]


def _count(db: Session, model: Any, *conditions: Any) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0


def _number(counts: dict[str, Any] | None, key: str) -> int | None:
    value = (counts or {}).get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _last_search(run: SearchRun | None) -> LastSearch | None:
    if run is None:
        return None
    return LastSearch(
        id=run.id,
        trigger=run.trigger,
        started_at=run.started_at,
        finished_at=run.finished_at,
        outcome=run.outcome,
        new_articles=_number(run.counts, "new_articles"),
        sources=_number(run.counts, "sources"),
        sources_failed=_number(run.counts, "sources_failed"),
    )


def _failed_sources(db: Session, run_id: int) -> list[str]:
    """Names of the sources that could not be consulted in a search (from the audit trail)."""
    return list(
        db.scalars(
            select(Source.name)
            .join(AuditEvent, AuditEvent.entity_id == cast(Source.id, String))
            .where(
                AuditEvent.search_run_id == run_id,
                AuditEvent.action == "source.consulted",
                AuditEvent.new_value["outcome"].astext == "failed",
            )
            .order_by(Source.name)
        )
    )


def _notices(db: Session, role: str, running: bool, last: SearchRun | None) -> list[Notice]:
    found: list[Notice] = []
    if running:
        found.append(Notice(code="search_in_progress", level="info"))
    if last is not None and last.outcome in ("failed", "interrupted"):
        code: Code = "search_failed" if last.outcome == "failed" else "search_interrupted"
        found.append(Notice(code=code, level="error" if last.outcome == "failed" else "warning"))
    if last is not None:
        names = _failed_sources(db, last.id)
        if names:
            found.append(
                Notice(
                    code="sources_failed",
                    level="warning",
                    count=len(names),
                    names=names[:MAX_NAMES],
                )
            )
    # Whether a stage was switched on is known from the last finished search (the backend does not
    # read the worker's flags).
    flags = {
        "awaiting_screening": _number(last.counts if last else None, "screening_enabled"),
        "awaiting_extraction": _number(last.counts if last else None, "extraction_enabled"),
    }
    for code, status in (
        ("awaiting_screening", "selected"),
        ("awaiting_extraction", "screened_in"),
    ):
        if count := _count(db, Article, Article.status == status):
            flag = flags[code]
            found.append(
                Notice(
                    code=code,
                    level="info",
                    count=count,
                    enabled=None if flag is None else bool(flag),
                )
            )
    for code, status in (
        ("screening_failed", "screening_failed"),
        ("extraction_failed", "extraction_failed"),
    ):
        if count := _count(db, Article, Article.status == status):
            found.append(Notice(code=code, level="warning", count=count))
    if role == "superadmin":  # only a super admin can act on them (Settings)
        if _count(db, Source, Source.active.is_(True)) == 0:
            found.append(Notice(code="no_active_source", level="info"))
        if _count(db, Product) == 0:
            found.append(Notice(code="no_products", level="info"))
    order = {"error": 0, "warning": 1, "info": 2}
    return sorted(found, key=lambda notice: order[notice.level])  # stable: the order above is kept


@router.get("")
def dashboard(session: Annotated[SessionInfo, Depends(require_user)]) -> DashboardInfo:
    with get_session() as db:
        now = datetime.now(UTC)
        monday = (now - timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        every = status_counts(db, Filters())
        duplicates = counts(db)
        latest = db.scalars(
            select(SearchRun).order_by(SearchRun.started_at.desc(), SearchRun.id.desc()).limit(1)
        ).first()
        finished = db.scalars(
            select(SearchRun)
            .where(SearchRun.finished_at.is_not(None))
            .order_by(SearchRun.finished_at.desc(), SearchRun.id.desc())
            .limit(1)
        ).first()
        return DashboardInfo(
            to_be_reviewed=every["to_be_reviewed"],
            to_be_reviewed_duplicates=duplicates.pending,
            duplicates=duplicates,
            cases_awaiting_duplicate_review=_count(db, Case, clinical_blocked()),
            cases_excluded_duplicate=_count(db, Case, Case.status == "excluded_duplicate"),
            in_progress=every["in_progress"],
            approved_this_week=_count(
                db,
                ClinicalDecision,
                ClinicalDecision.outcome == "approved",
                ClinicalDecision.created_at >= monday,
                ClinicalDecision.created_at < monday + timedelta(days=7),
            ),
            last_search=_last_search(latest),
            notices=_notices(
                db, session.role, bool(latest and latest.finished_at is None), finished
            ),
        )
