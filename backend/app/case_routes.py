"""Operational case views and authenticated clinical review (ADRs 0016, 0017 and 0023)."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel

from app import case_queries as queries
from app.auth import SessionInfo, require_same_origin, require_user
from app.case_detail import CaseDetail, load_detail
from app.case_queries import MAX_PAGE_SIZE, MAX_QUERY_LENGTH, Direction, Filters
from app.case_reports import ApprovedSheet, ReportInfo, approved_sheet, download, get_report
from app.clinical_decisions import (
    Approval,
    ClinicalDecisionResult,
    Rejection,
    approve_case,
    reject_case,
)
from app.clinical_draft import ClinicalDraft, load_draft
from app.clinical_edits import DraftEdit, save_draft
from app.config import Settings
from app.db import get_session

router = APIRouter(prefix="/cases", tags=["cases"], dependencies=[Depends(require_user)])

CaseType = Literal["possible_adverse_case", "possible_duplicate"]
CaseStatus = Literal[
    "to_be_reviewed", "in_progress", "approved", "excluded_rejected", "excluded_duplicate"
]
Priority = Literal["high", "medium", "low", "not_stated"]
Seriousness = Literal["fatal_life_threatening", "other_serious", "not_serious", "not_stated"]


def filters(
    q: Annotated[str | None, Query(max_length=MAX_QUERY_LENGTH)] = None,
    type: CaseType | None = None,  # noqa: A002 - the name of the query parameter
    status: Annotated[list[CaseStatus] | None, Query()] = None,  # repeat it for several
    priority: Priority | None = None,
    seriousness: Seriousness | None = None,
    journal_id: Annotated[int | Literal["none"] | None, Query()] = None,
    article_id: Annotated[int | None, Query(ge=1)] = None,
    day_zero_from: date | None = None,
    day_zero_to: date | None = None,
) -> Filters:
    """Every filter is a value of a closed list or a number; `journal_id=none` is no journal."""
    if isinstance(journal_id, int) and journal_id < 1:
        raise HTTPException(422, "journal_id must be a positive number or none")
    return Filters(
        q=q,
        type=type,
        status=tuple(dict.fromkeys(status or ())),
        priority=priority,
        seriousness=seriousness,
        journal_id=journal_id if isinstance(journal_id, int) else None,
        no_journal=journal_id == "none",
        article_id=article_id,
        day_zero_from=day_zero_from,
        day_zero_to=day_zero_to,
    )


Chosen = Annotated[Filters, Depends(filters)]
PageNumber = Annotated[int, Query(ge=1, le=100_000)]
PageSize = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]
Order = Annotated[Direction, Query(alias="dir")]


class Page(BaseModel):
    total: int
    page: int
    page_size: int


class JournalRow(BaseModel):
    journal_id: int | None  # None: the articles with no journal
    name: str | None
    articles: int
    events: int
    statuses: dict[str, int]
    latest_day_zero: date
    source_type: str | None
    access_type: str | None
    mixed_kinds: bool  # the articles come from sources of different type or access


class JournalPage(Page):
    items: list[JournalRow]


class ArticleRow(BaseModel):
    article_id: int
    title: str
    authors: list[str]
    year: int | None
    journal_id: int | None
    journal_name: str | None
    events: int
    statuses: dict[str, int]
    latest_day_zero: date


class ArticlePage(Page):
    items: list[ArticleRow]


class EventRow(BaseModel):
    id: int
    article_id: int
    article_title: str
    article_original_title: str | None = None
    report_id: int | None = None
    journal_id: int | None
    journal_name: str | None
    source_type: str | None
    access_type: str | None
    substance: str | None
    event: str | None  # the reported term
    type: CaseType
    status: CaseStatus
    priority: Literal["high", "medium", "low"] | None
    seriousness: Literal["fatal_life_threatening", "other_serious", "not_serious"] | None
    day_zero: date


class EventPage(Page):
    items: list[EventRow]


class StatusCounts(BaseModel):
    counts: dict[str, int]


JournalSort = Literal[
    "name",
    "articles",
    "events",
    "latest_day_zero",
    "to_be_reviewed",
    "in_progress",
    "approved",
    "excluded_rejected",
    "excluded_duplicate",
]
ArticleSort = Literal["title", "journal", "year", "events", "latest_day_zero"]
EventSort = Literal["id", "event", "type", "status", "priority", "seriousness", "day_zero"]


@router.get("/by-journal")
def journals(
    f: Chosen,
    sort: JournalSort = "latest_day_zero",
    direction: Order = "desc",
    page: PageNumber = 1,
    page_size: PageSize = 25,
) -> JournalPage:
    with get_session() as db:
        rows, total = queries.by_journal(db, f, sort, direction, page, page_size)
    items = [
        JournalRow(
            journal_id=r.journal_id,
            name=r.name,
            articles=r.articles,
            events=r.events,
            statuses=queries.statuses_of(r),
            latest_day_zero=r.latest_day_zero,
            source_type=r.source_type,
            access_type=r.access_type,
            mixed_kinds=r.mixed_kinds,
        )
        for r in rows
    ]
    return JournalPage(items=items, total=total, page=page, page_size=page_size)


@router.get("/by-article")
def articles(
    f: Chosen,
    sort: ArticleSort = "latest_day_zero",
    direction: Order = "desc",
    page: PageNumber = 1,
    page_size: PageSize = 25,
) -> ArticlePage:
    with get_session() as db:
        rows, total = queries.by_article(db, f, sort, direction, page, page_size)
    items = [
        ArticleRow(
            article_id=r.article_id,
            title=r.title,
            authors=r.authors or [],
            year=r.publication_year,
            journal_id=r.journal_id,
            journal_name=r.journal_name,
            events=r.events,
            statuses=queries.statuses_of(r),
            latest_day_zero=r.latest_day_zero,
        )
        for r in rows
    ]
    return ArticlePage(items=items, total=total, page=page, page_size=page_size)


@router.get("")
def events(
    f: Chosen,
    sort: EventSort = "day_zero",
    direction: Order = "desc",
    page: PageNumber = 1,
    page_size: PageSize = 25,
) -> EventPage:
    with get_session() as db:
        rows, total = queries.by_event(db, f, sort, direction, page, page_size)
    items = [
        EventRow(
            id=r.id,
            article_id=r.article_id,
            article_title=r.title,
            article_original_title=r.article_original_title,
            report_id=r.report_id,
            journal_id=r.journal_id,
            journal_name=r.journal_name,
            source_type=r.source_type,
            access_type=r.access_type,
            substance=r.substance,
            event=r.event,
            type=r.type,
            status=r.status,
            priority=r.priority,
            seriousness=r.seriousness,
            day_zero=r.day_zero,
        )
        for r in rows
    ]
    return EventPage(items=items, total=total, page=page, page_size=page_size)


@router.get("/status-counts")
def status_counts(
    f: Chosen, view: Literal["event", "article", "journal"] = "event"
) -> StatusCounts:
    """Cases per status under every filter but the status: the numbers on the tabs."""
    with get_session() as db:
        return StatusCounts(counts=queries.status_counts(db, f, event_view=view == "event"))


NOT_FOUND = "Case not found"
MAX_CASE_ID = 2**63 - 1  # the largest number the database can hold


def parse_case_id(case_id: str) -> int:
    if (
        len(case_id.lstrip("0")) > len(str(MAX_CASE_ID))
        or not case_id.isascii()
        or not case_id.isdigit()
    ):
        raise HTTPException(404, NOT_FOUND)
    value = int(case_id.lstrip("0") or "0")
    if not 0 < value <= MAX_CASE_ID:
        raise HTTPException(404, NOT_FOUND)
    return value


@router.get("/{case_id}/draft", responses={404: {"description": NOT_FOUND}})
def draft(case_id: str) -> ClinicalDraft:
    with get_session() as db:
        found = load_draft(db, parse_case_id(case_id))
    if found is None:
        raise HTTPException(404, NOT_FOUND)
    return found


@router.patch("/{case_id}/draft", dependencies=[Depends(require_same_origin)])
def patch_draft(
    case_id: str,
    edit: DraftEdit,
    session: Annotated[SessionInfo, Depends(require_user)],
    idempotency_key: Annotated[
        str, Header(min_length=16, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    ],
) -> ClinicalDraft:
    with get_session() as db:
        result = save_draft(db, parse_case_id(case_id), session.role, idempotency_key, edit)
        db.commit()
        return result


@router.post("/{case_id}/reject", dependencies=[Depends(require_same_origin)])
def reject(
    case_id: str,
    body: Rejection,
    session: Annotated[SessionInfo, Depends(require_user)],
    idempotency_key: Annotated[
        str, Header(min_length=16, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    ],
) -> ClinicalDecisionResult:
    with get_session() as db:
        result = reject_case(db, parse_case_id(case_id), session.role, idempotency_key, body)
        db.commit()
        return result


@router.post("/{case_id}/approve", dependencies=[Depends(require_same_origin)])
def approve(
    case_id: str,
    body: Approval,
    session: Annotated[SessionInfo, Depends(require_user)],
    idempotency_key: Annotated[
        str, Header(min_length=16, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    ],
) -> ClinicalDecisionResult:
    with get_session() as db:
        result = approve_case(
            db, parse_case_id(case_id), session.role, idempotency_key, body, Settings()
        )
        db.commit()
        return result


@router.get("/{case_id}", responses={404: {"description": NOT_FOUND}})
def detail(case_id: str) -> CaseDetail:
    """One case. An id that is not a positive whole number is as unknown as a missing case."""
    with get_session() as db:
        found = load_detail(db, parse_case_id(case_id), operative=True)
    if found is None:
        raise HTTPException(404, NOT_FOUND)
    return found


@router.get("/{case_id}/approved")
def approved(case_id: str) -> ApprovedSheet:
    with get_session() as db:
        return approved_sheet(db, parse_case_id(case_id))


@router.get("/{case_id}/reports/{report_id}")
def report_status(case_id: str, report_id: str) -> ReportInfo:
    with get_session() as db:
        return ReportInfo.model_validate(
            get_report(db, parse_case_id(case_id), parse_case_id(report_id))
        )


@router.get("/{case_id}/reports/{report_id}/download")
def download_report(
    case_id: str, report_id: str, session: Annotated[SessionInfo, Depends(require_user)]
) -> Response:
    with get_session() as db:
        response = download(
            db,
            parse_case_id(case_id),
            parse_case_id(report_id),
            session.role,
            Settings().storage_path,
        )
        db.commit()
        return response
