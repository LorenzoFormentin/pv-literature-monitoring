"""Read and review duplicate candidates with both authenticated operator roles."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request
from sqlalchemy import func, select

from app.auth import SessionInfo, require_user
from app.case_routes import Page, PageNumber, PageSize, Priority, Seriousness
from app.db import get_session
from app.duplicate_decisions import DecisionRequest, DecisionResult, decide
from app.duplicate_detail import Evidence, PairDetail, candidate_model, decision_query, view
from app.duplicate_queries import DuplicateCounts, Level, Method, PairRow, counts, filter_pending

router = APIRouter(prefix="/duplicates", tags=["duplicates"], dependencies=[Depends(require_user)])
CandidateID = Annotated[int, Path(gt=0, le=2**63 - 1)]


class PairPage(Page):
    items: list[PairRow]


class EvidencePage(Page):
    items: list[Evidence]


class DecisionPage(Page):
    items: list[DecisionResult]


@router.get("")
def list_duplicates(
    page: PageNumber = 1,
    page_size: PageSize = 25,
    level: Level | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    case_id: Annotated[int | None, Query(gt=0, le=2**63 - 1)] = None,
    source_id: Annotated[int | None, Query(gt=0, le=2**63 - 1)] = None,
    source: Annotated[str | None, Query(max_length=100)] = None,
    method: Method | None = None,
    priority: Priority | None = None,
    seriousness: Seriousness | None = None,
    day_zero_from: date | None = None,
    day_zero_to: date | None = None,
    late: bool | None = None,
) -> PairPage:
    if any("\x00" in value for value in (q, source) if value is not None):
        raise HTTPException(422, "Duplicate filters cannot contain null characters")
    stmt = filter_pending(
        level=level,
        q=q,
        case_id=case_id,
        source_id=source_id,
        source=source,
        method=method,
        priority=priority,
        seriousness=seriousness,
        day_zero_from=day_zero_from,
        day_zero_to=day_zero_to,
        late=late,
    )
    with get_session() as db:
        total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
        rows = db.execute(stmt.limit(page_size).offset((page - 1) * page_size)).mappings()
        return PairPage(
            items=[PairRow(**row) for row in rows], total=total, page=page, page_size=page_size
        )


@router.get("/counts")
def duplicate_counts() -> DuplicateCounts:
    with get_session() as db:
        return counts(db)


def require_pair(db, level: Level, candidate_id: int):  # noqa: ANN001, ANN201
    pair = db.get(candidate_model(level), candidate_id)
    if pair is None:
        raise HTTPException(404, "Duplicate candidate not found")
    return pair


@router.get("/{level}/{candidate_id}")
def duplicate_detail(level: Level, candidate_id: CandidateID) -> PairDetail:
    with get_session() as db:
        return view(db, level, require_pair(db, level, candidate_id))


@router.get("/{level}/{candidate_id}/evidence")
def duplicate_evidence(
    level: Level,
    candidate_id: CandidateID,
    page: PageNumber = 1,
    page_size: PageSize = 25,
) -> EvidencePage:
    detail = duplicate_detail(level, candidate_id)
    start = (page - 1) * page_size
    return EvidencePage(
        items=detail.evidence[start : start + page_size],
        total=len(detail.evidence),
        page=page,
        page_size=page_size,
    )


@router.get("/{level}/{candidate_id}/decisions")
def duplicate_history(
    level: Level,
    candidate_id: CandidateID,
    page: PageNumber = 1,
    page_size: PageSize = 25,
) -> DecisionPage:
    with get_session() as db:
        require_pair(db, level, candidate_id)
        stmt = decision_query(level, candidate_id)
        total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
        rows = db.scalars(stmt.limit(page_size).offset((page - 1) * page_size))
        return DecisionPage(
            items=[DecisionResult.from_record(row) for row in rows],
            total=total,
            page=page,
            page_size=page_size,
        )


def require_same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"} or (
        origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}"
    ):
        raise HTTPException(403, "Duplicate decisions require a same-origin request")
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(415, "Duplicate decisions require JSON")


@router.post("/{level}/{candidate_id}/decisions", dependencies=[Depends(require_same_origin)])
def submit_decision(
    level: Level,
    candidate_id: CandidateID,
    body: DecisionRequest,
    session: Annotated[SessionInfo, Depends(require_user)],
    idempotency_key: Annotated[
        str, Header(min_length=16, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    ],
) -> DecisionResult:
    with get_session() as db:
        result = decide(db, level, candidate_id, session.role, idempotency_key, body)
        db.commit()
        return result
