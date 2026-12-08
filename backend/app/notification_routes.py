"""Role-scoped notification inbox and monotonic read commands."""

import hmac
from datetime import datetime
from typing import Annotated, Literal
from uuid import uuid4

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from app.audit import Action, Event, record_event
from app.auth import Role, SessionInfo, require_same_origin, require_user
from app.config import Settings
from app.db import get_session
from app.duplicate_rules import article_pending, case_pending, clinical_visible
from app.models import (
    Case,
    CaseDuplicateCandidate,
    CaseReport,
    DuplicateCandidate,
    Notification,
    NotificationDelivery,
)

FeedFilter = Literal["all", "unread"]
NotificationID = Annotated[int, Field(gt=0, le=2**63 - 1)]
NotificationKind = Literal[
    "case_available",
    "case_reopened",
    "duplicate_pending",
    "source_errors",
    "search_failed",
    "report_available",
    "report_failed",
]
SafeReason = Literal["source_access", "configuration", "no_products", "interrupted", "other"]

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _session_for_feed(
    session: Annotated[SessionInfo, Depends(require_user)],
    expected_role: Annotated[Role | None, Header(alias="X-Notification-Role")] = None,
) -> SessionInfo:
    if expected_role is not None and expected_role != session.role:
        raise HTTPException(
            409, "Notification session changed", headers={"Cache-Control": "private, no-store"}
        )
    return session


SessionRole = Annotated[SessionInfo, Depends(_session_for_feed)]


class CaseDestination(BaseModel):
    kind: Literal["case", "approved_case"]
    case_id: int


class DuplicateDestination(BaseModel):
    kind: Literal["duplicate"] = "duplicate"
    level: Literal["article", "case"]
    candidate_id: int


class DashboardDestination(BaseModel):
    kind: Literal["dashboard"] = "dashboard"


Destination = Annotated[
    CaseDestination | DuplicateDestination | DashboardDestination, Field(discriminator="kind")
]


class NotificationItem(BaseModel):
    id: int
    kind: NotificationKind
    occurred_at: datetime
    published_at: datetime
    read_at: datetime | None
    destination: Destination | None
    destination_state: Literal["available", "superseded"]
    case_status: Literal["to_be_reviewed", "in_progress", "approved"] | None = None
    sources_failed: int | None = None
    sources_partial: int | None = None
    sources_unrecorded: int | None = None
    reason: SafeReason | None = None


class NotificationPage(BaseModel):
    items: list[NotificationItem]
    next_cursor: str | None
    observation_token: str | None


class UnreadCount(BaseModel):
    count: int


class ReadCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReadAllCommand(ReadCommand):
    observations: list[Annotated[str, Field(min_length=1, max_length=2048)]] = Field(
        min_length=1, max_length=100
    )


class ReadResult(BaseModel):
    read: int


class Cursor(BaseModel):
    id: NotificationID
    at: datetime
    status: FeedFilter


class Observation(BaseModel):
    ids: list[NotificationID] = Field(min_length=1, max_length=50)


def _token_key(purpose: str) -> bytes:
    secret = Settings().jwt_secret.get_secret_value().encode()
    return hmac.digest(secret, f"notification:{purpose}:v1".encode(), "sha256")


def _token(purpose: str, role: Role, data: BaseModel) -> str:
    return jwt.encode({"role": role, "data": data.model_dump(mode="json")}, _token_key(purpose))


def _read_token[T: BaseModel](purpose: str, role: Role, value: str, schema: type[T]) -> T:
    try:
        payload = jwt.decode(value, _token_key(purpose), algorithms=["HS256"])
        if payload.get("role") != role:
            raise ValueError("Wrong recipient role")
        return schema.model_validate(payload.get("data"))
    except (jwt.PyJWTError, ValueError, ValidationError):
        raise HTTPException(422, "Invalid notification token") from None


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


def _present(db: Session, rows: list) -> list[NotificationItem]:
    records = [notification for notification, _ in rows]
    case_ids = {item.case_id for item in records if item.case_id is not None}
    cases = (
        dict(
            db.execute(
                select(Case.id, Case.status).where(Case.id.in_(case_ids), clinical_visible())
            ).all()
        )
        if case_ids
        else {}
    )
    article_ids = {item.article_candidate_id for item in records if item.article_candidate_id}
    duplicate_ids = {item.case_candidate_id for item in records if item.case_candidate_id}
    pending_articles = (
        set(
            db.scalars(
                select(DuplicateCandidate.id).where(
                    DuplicateCandidate.id.in_(article_ids), article_pending()
                )
            )
        )
        if article_ids
        else set()
    )
    pending_cases = (
        set(
            db.scalars(
                select(CaseDuplicateCandidate.id).where(
                    CaseDuplicateCandidate.id.in_(duplicate_ids), case_pending()
                )
            )
        )
        if duplicate_ids
        else set()
    )
    report_ids = {item.report_id for item in records if item.report_id is not None}
    reports = (
        {
            row.case_id: row
            for row in db.scalars(
                select(CaseReport)
                .where(CaseReport.case_id.in_(case_ids))
                .order_by(CaseReport.case_id, CaseReport.version)
            )
        }
        if report_ids
        else {}
    )
    result = []
    for item, delivery in rows:
        destination = None
        case_status = cases.get(item.case_id)
        if item.kind in ("case_available", "case_reopened") and case_status:
            destination = CaseDestination(kind="case", case_id=item.case_id)
        elif item.article_candidate_id in pending_articles:
            destination = DuplicateDestination(
                level="article", candidate_id=item.article_candidate_id
            )
        elif item.case_candidate_id in pending_cases:
            destination = DuplicateDestination(level="case", candidate_id=item.case_candidate_id)
        elif item.kind in ("source_errors", "search_failed"):
            destination = DashboardDestination()
        elif item.kind in ("report_available", "report_failed") and case_status == "approved":
            latest = reports.get(item.case_id)
            expected = "available" if item.kind == "report_available" else "failed"
            if latest is not None and latest.id == item.report_id and latest.state == expected:
                destination = CaseDestination(kind="approved_case", case_id=item.case_id)
        result.append(
            NotificationItem(
                id=item.id,
                kind=item.kind,
                occurred_at=item.occurred_at,
                published_at=item.published_at,
                read_at=delivery.read_at,
                destination=destination,
                destination_state="available" if destination else "superseded",
                case_status=case_status,
                sources_failed=item.details.get("failed"),
                sources_partial=item.details.get("partial"),
                sources_unrecorded=item.details.get("unrecorded"),
                reason=item.details.get("reason"),
            )
        )
    return result


@router.get("")
def list_notifications(
    session: SessionRole,
    response: Response,
    status: FeedFilter = "all",
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
) -> NotificationPage:
    _private(response)
    role = session.role
    delivery = NotificationDelivery
    stmt = select(Notification, delivery).join(delivery).where(delivery.role == role)
    if status == "unread":
        stmt = stmt.where(delivery.read_at.is_(None))
    if cursor:
        position = _read_token("cursor", role, cursor, Cursor)
        if position.status != status:
            raise HTTPException(422, "Incompatible notification filter")
        stmt = stmt.where(
            tuple_(delivery.published_at, delivery.notification_id)
            < tuple_(position.at, position.id)
        )
    with get_session() as db:
        rows = list(
            db.execute(
                stmt.order_by(delivery.published_at.desc(), delivery.notification_id.desc()).limit(
                    limit + 1
                )
            )
        )
        items = _present(db, rows[:limit])
    next_cursor = None
    if len(rows) > limit:
        last = items[-1]
        next_cursor = _token(
            "cursor", role, Cursor(id=last.id, at=last.published_at, status=status)
        )
    observation = (
        _token("observation", role, Observation(ids=[item.id for item in items])) if items else None
    )
    return NotificationPage(items=items, next_cursor=next_cursor, observation_token=observation)


@router.get("/unread-count")
def unread_count(session: SessionRole, response: Response) -> UnreadCount:
    _private(response)
    with get_session() as db:
        count = db.scalar(
            select(func.count())
            .select_from(NotificationDelivery)
            .where(
                NotificationDelivery.role == session.role, NotificationDelivery.read_at.is_(None)
            )
        )
    return UnreadCount(count=count)


def _mark_read(role: Role, ids: set[int], collective: bool) -> ReadResult:
    delivery = NotificationDelivery
    with get_session() as db:
        rows = db.scalars(
            select(delivery)
            .where(delivery.role == role, delivery.notification_id.in_(ids))
            .order_by(delivery.notification_id)
            .with_for_update()
        ).all()
        if len(rows) != len(ids):
            raise HTTPException(404, "Notification not found")
        changed = [row for row in rows if row.read_at is None]
        if changed:
            for row in changed:
                row.read_at = func.clock_timestamp()
            record_event(
                db,
                Event(
                    action=Action.NOTIFICATION_READ_ALL if collective else Action.NOTIFICATION_READ,
                    actor_type="user",
                    actor_role=role,
                    entity_id=uuid4().hex if collective else str(changed[0].notification_id),
                    new_value={"notification_ids": [row.notification_id for row in changed]},
                ),
            )
            db.commit()
        return ReadResult(read=len(changed))


@router.put("/{notification_id}/read", dependencies=[Depends(require_same_origin)])
def mark_read(
    notification_id: Annotated[int, Path(gt=0, le=2**63 - 1)],
    _command: ReadCommand,
    session: SessionRole,
    response: Response,
) -> ReadResult:
    _private(response)
    return _mark_read(session.role, {notification_id}, collective=False)


@router.post("/read-all", dependencies=[Depends(require_same_origin)])
def mark_all_read(command: ReadAllCommand, session: SessionRole, response: Response) -> ReadResult:
    _private(response)
    ids = {
        item
        for token in command.observations
        for item in _read_token("observation", session.role, token, Observation).ids
    }
    return _mark_read(session.role, ids, collective=True)
