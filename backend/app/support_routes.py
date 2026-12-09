"""Accept technical support requests independently of the mail transport."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Annotated, Literal
from unicodedata import category
from uuid import UUID, uuid4

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, ValidationInfo, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from app.audit import SupportAction
from app.auth import Role, require_same_origin, require_user
from app.config import Settings
from app.db import get_session
from app.models import SupportTicket
from app.support_queue import active_count, admission_lock, audit_ticket

Page = Literal[
    "Dashboard",
    "Adverse events",
    "Duplicates",
    "Activity log",
    "Notifications",
    "Account",
    "Help",
    "Other",
    "Settings",
]
router = APIRouter(prefix="/support-tickets", tags=["support tickets"])


def error(status: int, code: str, retry_after: int | None = None) -> HTTPException:
    headers = {"Cache-Control": "private, no-store"}
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return HTTPException(status, {"code": code}, headers=headers)


class SupportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    subject: str = Field(min_length=1, max_length=120)
    page: Page
    description: str = Field(min_length=1, max_length=2000)

    @field_validator("subject", "description", mode="before")
    @classmethod
    def clean_text(cls, value: object, info: ValidationInfo) -> object:
        if not isinstance(value, str):
            return value
        allowed = "\n\r\t" if info.field_name == "description" else ""
        if any(
            category(char) in {"Cc", "Cs", "Zl", "Zp"} and char not in allowed for char in value
        ):
            raise ValueError("Invalid text")
        return value.replace("\r\n", "\n").replace("\r", "\n").strip()


class SupportReceipt(BaseModel):
    ticket_id: UUID
    created_at: datetime
    state: Literal["recorded"] = "recorded"


def submit(
    db: Session, settings: Settings, role: Role, key: UUID, body: SupportRequest
) -> SupportReceipt:
    digest = sha256(body.model_dump_json().encode()).hexdigest()
    admission_lock(db)
    existing = db.scalar(
        select(SupportTicket).where(
            SupportTicket.role == role,
            SupportTicket.idempotency_key == key,
        )
    )
    if existing is not None:
        if existing.request_digest != digest:
            raise error(409, "support_key_conflict")
        return SupportReceipt(ticket_id=existing.id, created_at=existing.created_at.astimezone(UTC))
    if not settings.support_mail_configured:
        raise error(503, "support_disabled")
    now = db.scalar(select(func.clock_timestamp()))
    cutoff = now - timedelta(seconds=settings.support_rate_window_seconds)
    recent = db.scalar(
        select(func.count())
        .select_from(SupportTicket)
        .where(
            SupportTicket.role == role,
            SupportTicket.created_at > cutoff,
        )
    )
    if recent >= settings.support_rate_per_role:
        raise error(429, "support_rate_limit", settings.support_rate_window_seconds)
    if active_count(db) >= settings.support_queue_limit:
        raise error(429, "support_queue_full")
    ticket_id = uuid4()
    ticket = SupportTicket(
        id=ticket_id,
        role=role,
        idempotency_key=key,
        request_digest=digest,
        **body.model_dump(),
        state="pending",
        attempts=0,
        created_at=now,
        updated_at=now,
        next_attempt_at=now,
        message_id=f"<{ticket_id}@literature-monitoring.example.invalid>",
    )
    db.add(ticket)
    audit_ticket(db, ticket, SupportAction.CREATED, role=role)
    receipt = SupportReceipt(ticket_id=ticket_id, created_at=now.astimezone(UTC))
    db.commit()
    return receipt


def acquire(settings: Settings, role: Role, key: UUID, body: SupportRequest) -> SupportReceipt:
    try:
        with get_session() as db:
            return submit(db, settings, role, key, body)
    except SQLAlchemyError:
        raise error(503, "support_unavailable") from None


def authorize(
    request: Request,
    lm_session: Annotated[str | None, Cookie()] = None,
    x_support_role: Annotated[str | None, Header()] = None,
) -> Role:
    try:
        session = require_user(lm_session)
    except HTTPException as exc:
        code = "support_session" if exc.status_code == 401 else "support_unavailable"
        raise error(exc.status_code, code) from None
    if x_support_role is not None and x_support_role != session.role:
        raise error(403, "support_session_changed")
    try:
        require_same_origin(request)
    except HTTPException as exc:
        code = "support_media_type" if exc.status_code == 415 else "support_origin"
        raise error(exc.status_code, code) from None
    return session.role


@router.post(
    "",
    status_code=202,
    openapi_extra={
        "parameters": [
            {
                "name": "Idempotency-Key",
                "in": "header",
                "required": True,
                "schema": {"type": "string", "format": "uuid"},
            }
        ],
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": SupportRequest.model_json_schema()},
            },
        },
    },
    responses={
        status: {"description": description}
        for status, description in {
            401: "Session required",
            403: "Origin rejected",
            409: "Idempotency conflict",
            413: "Body too large",
            415: "JSON required",
            422: "Invalid request",
            429: "Support limit reached",
            503: "Support unavailable",
        }.items()
    },
)
async def create_ticket(
    request: Request,
    response: Response,
    role: Annotated[Role, Depends(authorize)],
) -> SupportReceipt:
    response.headers["Cache-Control"] = "private, no-store"
    idempotency_key = request.headers.get("idempotency-key")
    if idempotency_key is None or len(idempotency_key) != 36:
        raise error(422, "support_invalid_key")
    try:
        key = UUID(idempotency_key)
    except ValueError:
        raise error(422, "support_invalid_key") from None
    if str(key) != idempotency_key:
        raise error(422, "support_invalid_key")
    settings = Settings()
    data = bytearray()
    try:
        async for chunk in request.stream():
            if len(data) + len(chunk) > settings.support_body_limit:
                raise error(413, "support_body_limit")
            data.extend(chunk)
        body = SupportRequest.model_validate_json(data)
    except (ValidationError, ClientDisconnect):
        raise error(422, "support_invalid_input") from None
    if body.page == "Settings" and role != "superadmin":
        raise error(422, "support_invalid_page")
    return await run_in_threadpool(acquire, settings, role, key, body)
