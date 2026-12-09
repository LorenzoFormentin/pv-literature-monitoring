"""Settings > Sources. A source is never deleted, only deactivated: articles reference it."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import AfterValidator, BaseModel, ConfigDict, HttpUrl, TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import scraper_client
from app.db import get_session
from app.models import Source
from app.settings_common import Name, SuperAdmin, flush_unique, record_change

MAX_URL_LENGTH = 2000
NAME_TAKEN = "A source with this name already exists"
SCRAPER_DOWN = "The scraper service is not reachable"

# Provisional values, from the Figma sample data (ADR 0010). The database stores free text.
SourceType = Literal["journal", "bulletin", "press_release", "news", "congress_proceedings"]
AccessType = Literal["open_access", "subscription"]


def _check_url(value: str) -> str:
    value = value.strip()
    if len(value) > MAX_URL_LENGTH or any(c.isspace() or not c.isprintable() for c in value):
        raise ValueError("not a valid address")
    if not value.lower().startswith(("http://", "https://")):
        raise ValueError("must start with http:// or https://")
    url = TypeAdapter(HttpUrl).validate_python(value)
    if url.username or url.password:
        raise ValueError("must not contain credentials")
    return value


class SourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    url: Annotated[str, AfterValidator(_check_url)] | None = None
    source_type: SourceType
    access_type: AccessType
    adapter: Name | None = None
    active: bool = False


class SourceInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    url: str | None
    source_type: str | None
    access_type: str | None
    adapter: str | None
    active: bool
    last_checked_at: datetime | None
    last_check_result: str | None


def _snapshot(source: Source) -> dict:
    return {field: getattr(source, field) for field in SourceInput.model_fields}


def _check_activation(body: SourceInput, current: Source | None) -> None:
    """An active source must be crawlable. The scraper is asked only when this can have changed."""
    if not body.active:
        return
    if not body.url or not body.adapter:
        raise HTTPException(422, "An active source needs an access link and an adapter")
    if body.access_type != "open_access":
        raise HTTPException(422, "Only open access sources can be activated")
    if current and current.active and current.adapter == body.adapter:
        return
    try:
        adapters = scraper_client.list_adapters()
    except scraper_client.ScraperUnavailable:
        raise HTTPException(503, SCRAPER_DOWN) from None
    if body.adapter not in adapters:
        raise HTTPException(422, "The scraper does not have this adapter")


def _save(db: Session, source: Source, body: SourceInput) -> None:
    for field, value in body.model_dump().items():
        setattr(source, field, value)
    db.add(source)
    flush_unique(db, NAME_TAKEN)


router = APIRouter(prefix="/sources", tags=["sources"])


@router.get("")
def list_sources(session: SuperAdmin) -> list[SourceInfo]:
    with get_session() as db:
        rows = db.scalars(select(Source).order_by(func.lower(Source.name)))
        return [SourceInfo.model_validate(row) for row in rows]


@router.get("/adapters")
def list_adapters(session: SuperAdmin) -> list[str]:
    try:
        return scraper_client.list_adapters()
    except scraper_client.ScraperUnavailable:
        raise HTTPException(503, SCRAPER_DOWN) from None


@router.post("", status_code=201)
def create_source(body: SourceInput, session: SuperAdmin) -> SourceInfo:
    _check_activation(body, None)
    with get_session() as db:
        source = Source()
        _save(db, source, body)
        record_change(db, session.role, "source.created", source.id, new=_snapshot(source))
        db.commit()
        return SourceInfo.model_validate(source)


@router.put("/{source_id}")
def update_source(source_id: int, body: SourceInput, session: SuperAdmin) -> SourceInfo:
    with get_session() as db:
        # key_share: articles that reference the source can still be inserted.
        source = db.get(Source, source_id, with_for_update={"key_share": True})
        if source is None:
            raise HTTPException(404, "Source not found")
        old = _snapshot(source)
        if body.model_dump() != old:
            _check_activation(body, source)
            _save(db, source, body)
            record_change(db, session.role, "source.updated", source.id, old, _snapshot(source))
            db.commit()
        return SourceInfo.model_validate(source)
