"""Durable export request identity and selection of the capture version."""

import json
from datetime import UTC, date, datetime, time, timedelta
from hashlib import sha256
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.activity_policy import PROJECTION_VERSION, Role
from app.models import ActivityExport, ActivityExportArtifact, ActivityExportRequest, SearchRun


class ExportScope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["run", "date_range"]
    run_id: Annotated[int, Field(gt=0, le=2**63 - 1)] | None = None
    first_date: date | None = None
    last_date: date | None = None

    @model_validator(mode="after")
    def check_scope(self) -> Self:
        if self.kind == "run":
            if self.run_id is None or self.first_date is not None or self.last_date is not None:
                raise ValueError("A run scope requires only a run ID")
        elif (
            self.run_id is not None
            or self.first_date is None
            or self.last_date is None
            or not self.first_date <= self.last_date < date.max
        ):
            raise ValueError("A date range requires two valid UTC dates in ascending order")
        return self

    def bounds(self) -> tuple[datetime | None, datetime | None]:
        if self.first_date is None or self.last_date is None:
            return None, None
        return (
            datetime.combine(self.first_date, time.min, tzinfo=UTC),
            datetime.combine(self.last_date + timedelta(days=1), time.min, tzinfo=UTC),
        )


class ExportRequestError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _digest(data: dict) -> str:
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def submit(
    db: Session,
    role: Role,
    request_key: str,
    scope: ExportScope,
    *,
    filters: dict,
    refresh: bool,
    max_days: int,
    max_queued: int,
) -> tuple[ActivityExport, bool]:
    """Return a version and whether it was created. The caller owns commit and audit."""
    if not 1 <= len(request_key) <= 128 or "\x00" in request_key:
        raise ExportRequestError("invalid_key")
    scope_data = scope.model_dump(mode="json") | {"filters": filters}
    request_digest = _digest(scope_data | {"refresh": refresh})
    scope_digest = _digest(scope_data | {"projection_version": PROJECTION_VERSION})
    # A role-wide transaction lock covers request aliases, version allocation and queue limits.
    # The next SELECT at READ COMMITTED observes the previous lock holder's committed request.
    db.execute(select(func.pg_advisory_xact_lock(0x4C4D5436, 1 if role == "user" else 2)))
    prior = db.get(ActivityExportRequest, (role, request_key))
    if prior is not None:
        if prior.request_digest != request_digest:
            raise ExportRequestError("key_conflict")
        return db.get_one(ActivityExport, prior.export_id), False

    start, end = scope.bounds()
    if start is not None and end is not None and (end - start).days > max_days:
        raise ExportRequestError("range_limit")
    if scope.run_id is not None:
        run = db.get(SearchRun, scope.run_id)
        if run is None:
            raise ExportRequestError("run_missing")
        if run.finished_at is None:
            raise ExportRequestError("run_open")

    latest = db.scalar(
        select(ActivityExport)
        .where(ActivityExport.role == role, ActivityExport.scope_digest == scope_digest)
        .order_by(ActivityExport.version.desc())
        .limit(1)
    )
    create = latest is None or refresh
    if create:
        rendering = (
            select(ActivityExportArtifact.id)
            .where(
                ActivityExportArtifact.snapshot_id == ActivityExport.id,
                ActivityExportArtifact.state.in_(("pending", "generating")),
            )
            .exists()
        )
        queued = db.scalar(
            select(func.count())
            .select_from(ActivityExport)
            .where(
                ActivityExport.role == role,
                or_(ActivityExport.state.in_(("pending", "capturing")), rendering),
            )
        )
        if queued is not None and queued >= max_queued:
            raise ExportRequestError("queue_limit")
        export = ActivityExport(
            role=role,
            scope=scope.kind,
            run_id=scope.run_id,
            range_start=start,
            range_end=end,
            filters=filters,
            scope_digest=scope_digest,
            version=latest.version + 1 if latest else 1,
            projection_version=PROJECTION_VERSION,
        )
        db.add(export)
        db.flush()
    else:
        assert latest is not None
        export = latest
    db.add(
        ActivityExportRequest(
            role=role,
            request_key=request_key,
            request_digest=request_digest,
            export_id=export.id,
        )
    )
    db.flush()
    return export, create
