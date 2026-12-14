"""Authenticated read API for the Activity log."""

import hmac
from contextlib import nullcontext
from datetime import datetime
from hashlib import sha256
from typing import Annotated, Literal

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import String, case, cast, func, literal, or_, select, text, tuple_, union_all
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.orm import Session

from app.activity_policy import PROJECTION_VERSION, Channel, projected_events
from app.activity_provenance import RunRelation, event_relations
from app.activity_run_status import (
    SourceObservation,
    WorkObservation,
    sources_observed,
    work_observed,
)
from app.audit import Action
from app.auth import SessionInfo, require_user
from app.config import Settings
from app.db import get_session
from app.models import SearchRun

# The summary list of the Activity log page: one row per search run and one per operator
# intervention (ADR 0034). The whole trail stays in the run page, in the default list and in
# the Word export of a date range.
OPERATOR_ACTIONS = (
    Action.CASE_DRAFT_SAVED,
    Action.CASE_CLINICALLY_APPROVED,
    Action.CASE_APPROVED,
    Action.CASE_CLINICALLY_REJECTED,
    Action.CASE_REJECTED,
    Action.DUPLICATE_DECIDED,
    Action.ARTICLE_DUPLICATE_CONFIRMED,
    Action.ARTICLE_DUPLICATE_DISMISSED,
    Action.CASE_DUPLICATE_CONFIRMED,
    Action.CASE_DUPLICATE_DISMISSED,
    Action.SOURCE_CREATED,
    Action.SOURCE_UPDATED,
    Action.PRODUCT_CREATED,
    Action.PRODUCT_UPDATED,
    Action.PRODUCT_DELETED,
    Action.SETTINGS_UPDATED,
)

router = APIRouter(prefix="/activity-log", tags=["activity log"])
Reader = Annotated[SessionInfo, Depends(require_user)]
RunId = Annotated[int, Field(gt=0, le=2**63 - 1)]


class Filters(BaseModel):
    start: AwareDatetime | None = None
    end: AwareDatetime | None = None
    category: Annotated[str, Field(max_length=32)] | None = None
    action: Action | None = None
    actor: Literal["agent", "system", "user"] | None = None
    role: Literal["user", "superadmin"] | None = None
    resource: Literal["case", "article", "run", "source"] | None = None
    resource_id: RunId | None = None
    run_id: RunId | None = None
    result: Annotated[str, Field(max_length=32)] | None = None
    q: Annotated[str, Field(max_length=100)] | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 25
    cursor: Annotated[str, Field(max_length=1024)] | None = None


class ListFilters(Filters):
    summary: bool = False


class TechnicalRelease(BaseModel):
    state: Literal["recorded", "unavailable", "fingerprint_omitted"]
    release: str | None = None


class ActivityRow(BaseModel):
    kind: Literal["run", "event"]
    reference: str
    occurred_at: datetime
    action: str
    category: str
    actor_type: str
    actor_role: str | None
    run_id: int | None
    article_id: int | None
    case_id: int | None
    source_id: int | None
    pair_level: Literal["article", "case"] | None
    pending_pair_id: int | None
    current_report_state: Literal["pending", "generating", "available", "failed"] | None
    result: str | None
    motivation_recorded: bool
    relations: list[RunRelation] = Field(default_factory=list)
    technical_releases: dict[
        Literal["screening_criteria", "prompt", "comparison_policy", "clinical_schema"],
        TechnicalRelease,
    ] = Field(default_factory=dict)


def _technical_releases(row) -> dict:
    action = row["action"]
    values = {}
    if action in (Action.ARTICLE_SCREENED, Action.ARTICLE_SCREENING_FAILED):
        values["screening_criteria"] = row["criteria_release"]
    if action in (
        Action.ARTICLE_SCREENED,
        Action.ARTICLE_SCREENING_FAILED,
        Action.ARTICLE_EXTRACTED,
        Action.ARTICLE_EXTRACTION_FAILED,
        Action.CASE_CREATED,
        Action.CASE_DUPLICATE_EXPLAINED,
    ):
        values["prompt"] = row["prompt_release"]
    if action in (Action.ARTICLE_DEDUP_CHECKED, Action.CASE_DEDUP_CHECKED):
        values["comparison_policy"] = row["comparison_release"]
    if action in (Action.ARTICLE_EXTRACTED, Action.ARTICLE_EXTRACTION_FAILED, Action.CASE_CREATED):
        values["clinical_schema"] = None
    result = {
        key: TechnicalRelease(state="recorded" if value else "unavailable", release=value)
        for key, value in values.items()
    }
    if row["schema_fingerprint_recorded"]:
        result["clinical_schema"] = TechnicalRelease(state="fingerprint_omitted")
    return result


class RunSummary(BaseModel):
    id: int
    counts: dict[str, int]


class ActivityPage(BaseModel):
    items: list[ActivityRow]
    next_cursor: str | None
    # Closing counts of the runs on this page, to describe them. Not part of an export.
    runs: list[RunSummary] = Field(default_factory=list)


class RunDetail(BaseModel):
    id: int
    started_at: datetime
    finished_at: datetime | None
    trigger: str
    requested_by: str | None
    state: Literal["running", "succeeded", "failed", "interrupted"]
    selected_source_ids: list[int]
    sources_observed: list[SourceObservation]
    work_observed: list[WorkObservation]
    closure_failure: Literal["no_products", "configuration", "source_access"] | None
    closing_counts: dict[str, int]
    counts_recorded: bool
    coverage_notes: list[str]


_CLOSING_COUNTS = frozenset(
    {
        "awaiting_duplicate_review",
        "awaiting_clinical_review",
        "sources",
        "sources_failed",
        "new_articles",
        "selected",
        "discarded",
        "screening_enabled",
        "screened_in",
        "screened_out",
        "screening_failed",
        "extraction_enabled",
        "cases_created",
        "no_case_found",
        "extraction_failed",
        "awaiting_extraction",
        "awaiting_screening",
        "not_judged",
    }
)


def _closing_counts(counts: dict | None) -> dict[str, int]:
    return {
        key: value
        for key, value in (counts or {}).items()
        if key in _CLOSING_COUNTS and type(value) is int and value >= 0
    }


def _key(purpose: str) -> bytes:
    secret = Settings().jwt_secret.get_secret_value().encode()
    return hmac.digest(secret, f"activity:{PROJECTION_VERSION}:{purpose}".encode(), "sha256")


class Boundary(BaseModel):
    at: AwareDatetime
    reference: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


def _boundary(filters: Filters, reader: Reader, run_id: int | None) -> tuple[str, Boundary | None]:
    context = filters.model_dump_json(exclude={"cursor"})
    scope = sha256(f"{reader.role}:{run_id}:next:{context}".encode()).hexdigest()
    if filters.cursor is None:
        return scope, None
    try:
        claims = jwt.decode(filters.cursor, _key("cursor"), algorithms=["HS256"])
        if claims.get("scope") != scope:
            raise ValueError("Cursor scope changed")
        return scope, Boundary.model_validate(claims.get("boundary"))
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(422, "Invalid activity cursor") from None


def activity_page(
    reader: SessionInfo,
    filters: Filters,
    run_id: int | None = None,
    *,
    channel: Channel = "activity",
    session: Session | None = None,
) -> ActivityPage:
    if any(
        value is not None and "\x00" in value
        for value in (filters.q, filters.result, filters.category)
    ):
        raise HTTPException(422, "Invalid activity filter")
    if filters.start and filters.end and filters.start >= filters.end:
        raise HTTPException(422, "Invalid activity interval")
    if filters.resource_id is not None and filters.resource is None:
        raise HTTPException(422, "Activity resource type is required")
    scope, boundary = _boundary(filters, reader, run_id)
    summary = isinstance(filters, ListFilters) and filters.summary
    events = projected_events(reader.role, channel)
    e = events.c
    relation = event_relations(events)
    rel = relation.c
    relations = (
        select(
            func.jsonb_agg(
                aggregate_order_by(
                    func.jsonb_build_object(
                        "kind",
                        rel.kind,
                        "run_id",
                        rel.run_id,
                        "evidence",
                        rel.evidence,
                        "reliability",
                        case((rel.kind == "unknown", "ambiguous"), else_="recorded"),
                    ),
                    rel.kind,
                    rel.run_id,
                    rel.evidence,
                )
            )
        )
        .select_from(relation)
        .where(rel.run_id.is_not(None) | (rel.kind == "unknown"))
        .correlate(events)
        .scalar_subquery()
    )
    row_key = _key(f"row:{reader.role}").hex()
    rows = select(
        literal("event").label("kind"),
        func.md5(literal(f"{row_key}:event:") + cast(e.id, String)).label("reference"),
        e.occurred_at,
        e.action,
        e.category,
        e.actor_type,
        e.actor_role,
        e.execution_run_id.label("run_id"),
        e.article_id,
        e.case_id,
        e.source_id,
        e.pair_level,
        e.pending_pair_id if channel == "activity" else literal(None).label("pending_pair_id"),
        e.current_report_state,
        (func.coalesce(e.result, "succeeded").label("result") if summary else e.result),
        e.motivation_recorded,
        relations.label("relations"),
        e.criteria_release,
        e.prompt_release,
        e.comparison_release,
        e.schema_fingerprint_recorded,
    )
    selected_run = run_id if run_id is not None else filters.run_id
    if selected_run is not None:
        rows = rows.where(
            select(literal(1))
            .select_from(relation)
            .where(rel.run_id == selected_run)
            .correlate(events)
            .exists()
        )
    if run_id is None and channel == "activity":
        rows = (
            rows.where(e.actor_type == "user", e.action.in_(OPERATOR_ACTIONS))
            if summary
            else rows.where(
                e.category != "search",
                or_(e.execution_run_id.is_(None), e.category == "source", e.result == "failed"),
            )
        )
        run = SearchRun
        run_rows = select(
            literal("run"),
            func.md5(literal(f"{row_key}:run:") + cast(run.id, String)),
            run.started_at,
            literal("search_run"),
            literal("search"),
            (
                literal("agent")
                if summary
                else case((run.requested_by.is_(None), "system"), else_="user")
            ),
            run.requested_by,
            run.id,
            literal(None),
            literal(None),
            literal(None),
            literal(None),
            literal(None),
            literal(None),
            func.coalesce(run.outcome, "running"),
            literal(False),
            literal(None),
            literal(None),
            literal(None),
            literal(None),
            literal(False),
        )
        if selected_run is not None:
            run_rows = run_rows.where(run.id == selected_run)
        rows = union_all(rows, run_rows)
    page = rows.subquery()
    c = page.c
    query = select(page)
    for column, value in (
        (c.category, filters.category),
        (c.action, filters.action),
        (c.actor_type, filters.actor),
        (c.actor_role, filters.role),
        (c.result, filters.result),
    ):
        if value is not None:
            query = query.where(column == value)
    if filters.resource is not None:
        resource = {
            "case": c.case_id,
            "article": c.article_id,
            "run": c.run_id,
            "source": c.source_id,
        }[filters.resource]
        query = query.where(
            resource.is_not(None)
            if filters.resource_id is None
            else resource == filters.resource_id
        )
    if filters.q:
        query = query.where(
            or_(
                c.action.icontains(filters.q, autoescape=True),
                c.category.icontains(filters.q, autoescape=True),
                c.result.icontains(filters.q, autoescape=True),
                *(
                    cast(col, String) == filters.q
                    for col in (
                        c.run_id,
                        c.case_id,
                        c.article_id,
                        c.source_id,
                    )
                ),
            )
        )
    if filters.start:
        query = query.where(c.occurred_at >= filters.start)
    if filters.end:
        query = query.where(c.occurred_at < filters.end)
    if boundary:
        query = query.where(
            tuple_(c.occurred_at, c.reference) < tuple_(boundary.at, boundary.reference)
        )
    with nullcontext(session) if session is not None else get_session() as db:
        # JIT compilation dominates this bounded read on PostgreSQL 17 when
        # several visibility predicates are inlined. Scope this to the read transaction.
        db.execute(text("SET LOCAL jit = off"))
        if run_id is not None and db.get(SearchRun, run_id) is None:
            raise HTTPException(404, "Search run not found")
        matches = (
            db.execute(
                query.order_by(c.occurred_at.desc(), c.reference.desc()).limit(filters.limit + 1)
            )
            .mappings()
            .all()
        )
        summaries = []
        if summary and run_id is None:
            shown = [row["run_id"] for row in matches[: filters.limit] if row["kind"] == "run"]
            summaries = [
                RunSummary(id=run.id, counts=_closing_counts(run.counts))
                for run in db.scalars(select(SearchRun).where(SearchRun.id.in_(shown)))
            ]
    items = [
        ActivityRow.model_validate(
            dict(row)
            | {
                "relations": row["relations"] or [],
                "technical_releases": _technical_releases(row),
            }
        )
        for row in matches[: filters.limit]
    ]
    cursor = None
    if len(matches) > filters.limit:
        last = items[-1]
        data = Boundary(at=last.occurred_at, reference=last.reference)
        cursor = jwt.encode(
            {"scope": scope, "boundary": data.model_dump(mode="json")}, _key("cursor")
        )
    return ActivityPage(items=items, next_cursor=cursor, runs=summaries)


@router.get("")
def activity(
    reader: Reader, filters: Annotated[ListFilters, Query()], response: Response
) -> ActivityPage:
    response.headers["Cache-Control"] = "private, no-store"
    return activity_page(reader, filters)


@router.get("/runs/{run_id}/events")
def run_events(
    run_id: RunId, reader: Reader, filters: Annotated[Filters, Query()], response: Response
) -> ActivityPage:
    response.headers["Cache-Control"] = "private, no-store"
    return activity_page(reader, filters, run_id)


@router.get("/runs/{run_id}")
def run_detail(run_id: RunId, reader: Reader, response: Response) -> RunDetail:
    response.headers["Cache-Control"] = "private, no-store"
    with get_session() as db:
        return activity_run_detail(db, run_id, reader)


def activity_run_detail(
    db: Session, run_id: int, reader: SessionInfo, channel: Channel = "activity"
) -> RunDetail:
    db.execute(text("SET LOCAL jit = off"))
    run = db.get(SearchRun, run_id)
    if run is None:
        raise HTTPException(404, "Search run not found")
    events = projected_events(reader.role, channel)
    e = events.c
    closure_failure = db.scalar(
        select(e.result)
        .where(e.execution_run_id == run_id, e.action == Action.SEARCH_RUN_COMPLETED)
        .order_by(e.occurred_at.desc(), e.id.desc())
        .limit(1)
    )
    return RunDetail(
        id=run.id,
        started_at=run.started_at,
        finished_at=run.finished_at,
        trigger=run.trigger,
        requested_by=run.requested_by,
        state=run.outcome or "running",
        selected_source_ids=run.source_ids,
        sources_observed=sources_observed(db, events, run_id, run.source_ids),
        work_observed=work_observed(db, run_id),
        closure_failure=closure_failure,
        counts_recorded=run.counts is not None,
        coverage_notes=[
            "Succeeded can include partial failures.",
            "Awaiting screening, awaiting extraction and not judged count "
            "the selected source population.",
            "Event time records insertion. It does not establish visibility at run closure.",
        ],
        closing_counts=_closing_counts(run.counts),
    )
