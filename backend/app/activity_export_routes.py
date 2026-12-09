"""Authorized request and status endpoint for T26 exports."""

import hmac
from datetime import datetime
from secrets import token_hex
from typing import Annotated, Literal

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.activity_export_access import can_access
from app.activity_export_requests import ExportRequestError, ExportScope, submit
from app.activity_files import verified_bytes
from app.activity_routes import Reader, RunId, _key
from app.audit import Action, Event, record_event
from app.auth import require_same_origin
from app.config import Settings
from app.db import get_session
from app.models import ActivityExport, ActivityExportArtifact, ActivityExportSnapshot

router = APIRouter(prefix="/activity-exports", tags=["activity exports"])
MAX_REVALIDATION_ROWS = 10_000
REVALIDATION_TIMEOUT_MS = 5_000
MAX_VERSIONS_PAGE = 10
MAX_VERSIONS_SCAN = 20
_MISSING = "Activity export not found"
_MIME = {
    "word": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "json": "application/json",
}


class ExportFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Annotated[str, Field(max_length=32)] | None = None
    action: Action | None = None
    actor: Literal["agent", "system", "user"] | None = None
    role: Literal["user", "superadmin"] | None = None
    resource: Literal["case", "article", "run", "source"] | None = None
    resource_id: RunId | None = None
    run_id: RunId | None = None
    result: Annotated[str, Field(max_length=32)] | None = None
    q: Annotated[str, Field(max_length=100)] | None = None


class ExportCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: ExportScope
    filters: ExportFilters = Field(default_factory=ExportFilters)
    refresh: bool = False


class ArtifactVersion(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    format: Literal["word", "json"]
    version: int
    renderer_version: int
    schema_version: int
    state: Literal["pending", "generating", "available", "failed"]
    replaces_version: int | None


class ExportStatus(BaseModel):
    id: int
    version: int
    scope: Literal["run", "date_range"]
    run_id: int | None
    state: Literal["pending", "capturing", "captured", "failed"]
    requested_at: datetime
    captured_at: datetime | None
    failure_code: (
        Literal[
            "capture_failed",
            "capture_timeout",
            "snapshot_byte_limit",
            "snapshot_row_limit",
            "projection_unavailable",
        ]
        | None
    )
    artifacts: list[ArtifactVersion]


class ExportVersionPage(BaseModel):
    items: list[ExportStatus]
    next_cursor: str | None


def _version_cursor(anchor: ActivityExport, version: int) -> str:
    nonce = token_hex(16)
    mask = int.from_bytes(hmac.digest(_key("version-mask"), bytes.fromhex(nonce), "sha256")[:4])
    return jwt.encode(
        {"anchor": anchor.id, "role": anchor.role, "nonce": nonce, "position": version ^ mask},
        _key("version-cursor"),
        algorithm="HS256",
    )


def _version_boundary(anchor: ActivityExport, cursor: str) -> int:
    try:
        token = jwt.decode(cursor, _key("version-cursor"), algorithms=["HS256"])
        if token["anchor"] != anchor.id or token["role"] != anchor.role:
            raise ValueError
        nonce = bytes.fromhex(token["nonce"])
        if len(nonce) != 16 or type(token["position"]) is not int:
            raise ValueError
        mask = int.from_bytes(hmac.digest(_key("version-mask"), nonce, "sha256")[:4])
        version = token["position"] ^ mask
        if not 0 < version <= 2**31 - 1:
            raise ValueError
        return version
    except (jwt.PyJWTError, ValueError, KeyError, TypeError):
        raise HTTPException(422, "Invalid export version cursor") from None


def _status(db: Session, job: ActivityExport) -> ExportStatus:
    capture = db.get(ActivityExportSnapshot, job.id)
    artifacts = db.scalars(
        select(ActivityExportArtifact)
        .where(ActivityExportArtifact.snapshot_id == job.id)
        .order_by(ActivityExportArtifact.format, ActivityExportArtifact.version.desc())
    )
    return ExportStatus(
        id=job.id,
        version=job.version,
        scope=job.scope,
        run_id=job.run_id,
        state=job.state,
        requested_at=job.requested_at,
        captured_at=capture.captured_at if capture else None,
        failure_code=job.failure_code,
        artifacts=[ArtifactVersion.model_validate(row) for row in artifacts],
    )


def _prepare(db: Session, *, consistent: bool) -> None:
    if consistent:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    db.execute(select(func.set_config("statement_timeout", str(REVALIDATION_TIMEOUT_MS), True)))


def _authorized(db: Session, export_id: int, reader: Reader) -> ActivityExport:
    job = db.get(ActivityExport, export_id)
    if job is None or not can_access(db, job, reader.role, max_scan=MAX_REVALIDATION_ROWS):
        raise HTTPException(404, _MISSING)
    return job


@router.post("", status_code=202, dependencies=[Depends(require_same_origin)])
def create_export(
    command: ExportCommand,
    reader: Reader,
    response: Response,
    request_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
) -> ExportStatus:
    response.headers["Cache-Control"] = "private, no-store"
    filters = command.filters.model_dump(mode="json", exclude_none=True)
    if command.scope.kind == "run" and filters:
        raise HTTPException(422, "Run exports capture the complete authorized run")
    if command.filters.resource_id is not None and command.filters.resource is None:
        raise HTTPException(422, "Activity resource type is required")
    if any(isinstance(value, str) and "\x00" in value for value in filters.values()):
        raise HTTPException(422, "Invalid activity filter")
    with get_session() as db:
        _prepare(db, consistent=False)
        settings = Settings()
        try:
            job, created = submit(
                db,
                reader.role,
                request_key,
                command.scope,
                filters=filters,
                refresh=command.refresh,
                max_days=settings.activity_export_max_interval_days,
                max_queued=settings.activity_export_max_pending_per_role,
            )
        except ExportRequestError as error:
            statuses = {
                "run_missing": 404,
                "run_open": 409,
                "key_conflict": 409,
                "queue_limit": 429,
            }
            raise HTTPException(statuses.get(error.code, 422), error.code) from None
        if not can_access(db, job, reader.role, max_scan=MAX_REVALIDATION_ROWS):
            raise HTTPException(409, "Export is no longer authorized. Request a new capture.")
        if created:
            record_event(
                db,
                Event(
                    action=Action.EXPORT_REQUESTED,
                    actor_type="user",
                    actor_role=reader.role,
                    entity_id=str(job.id),
                    new_value={"version": job.version, "state": job.state},
                ),
            )
        outcome = _status(db, job)
        db.commit()
        return outcome


@router.get("/{export_id}")
def export_status(export_id: RunId, reader: Reader, response: Response) -> ExportStatus:
    response.headers["Cache-Control"] = "private, no-store"
    with get_session() as db:
        _prepare(db, consistent=True)
        return _status(db, _authorized(db, export_id, reader))


@router.get("/{export_id}/versions")
def export_versions(
    export_id: RunId,
    reader: Reader,
    response: Response,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
) -> ExportVersionPage:
    response.headers["Cache-Control"] = "private, no-store"
    with get_session() as db:
        _prepare(db, consistent=True)
        anchor = _authorized(db, export_id, reader)
        query = select(ActivityExport).where(
            ActivityExport.role == reader.role, ActivityExport.scope_digest == anchor.scope_digest
        )
        if cursor is not None:
            query = query.where(ActivityExport.version < _version_boundary(anchor, cursor))
        candidates = db.scalars(
            query.order_by(ActivityExport.version.desc()).limit(MAX_VERSIONS_SCAN + 1)
        ).all()
        items = []
        scanned = 0
        for row in candidates[:MAX_VERSIONS_SCAN]:
            scanned += 1
            if row.id == anchor.id or can_access(
                db, row, reader.role, max_scan=MAX_REVALIDATION_ROWS
            ):
                items.append(_status(db, row))
                if len(items) == MAX_VERSIONS_PAGE:
                    break
        continuation = (
            _version_cursor(anchor, candidates[scanned - 1].version)
            if scanned and scanned < len(candidates)
            else None
        )
        return ExportVersionPage(items=items, next_cursor=continuation)


@router.get("/{export_id}/artifacts/{format_name}/{version}/download", response_class=Response)
def export_download(
    export_id: RunId,
    format_name: Literal["word", "json"],
    version: RunId,
    reader: Reader,
) -> Response:
    if version > 2**31 - 1:
        raise HTTPException(404, _MISSING)
    with get_session() as db:
        _prepare(db, consistent=True)
        job = _authorized(db, export_id, reader)
        artifact = db.scalar(
            select(ActivityExportArtifact).where(
                ActivityExportArtifact.snapshot_id == job.id,
                ActivityExportArtifact.format == format_name,
                ActivityExportArtifact.version == version,
            )
        )
        if artifact is None:
            raise HTTPException(404, _MISSING)
        if artifact.state != "available":
            raise HTTPException(409, "Activity artifact unavailable")
        try:
            content = verified_bytes(Settings().storage_path, artifact)
        except OSError:
            raise HTTPException(409, "Activity artifact unavailable") from None
        prepared = (artifact.id, artifact.storage_key, artifact.size, artifact.sha256)
        # A long file read must not retain an authorization view predating its completion.
        db.rollback()
        _prepare(db, consistent=True)
        job = _authorized(db, export_id, reader)
        current = db.get(ActivityExportArtifact, prepared[0])
        if (
            current is None
            or current.state != "available"
            or (current.snapshot_id, current.format, current.version)
            != (export_id, format_name, version)
            or (current.id, current.storage_key, current.size, current.sha256) != prepared
        ):
            raise HTTPException(409, "Activity artifact unavailable")
        record_event(
            db,
            Event(
                action=Action.EXPORT_DOWNLOADED,
                actor_type="user",
                actor_role=reader.role,
                entity_id=str(job.id),
                new_value={"format": format_name, "artifact_version": version},
            ),
        )
        extension = "docx" if format_name == "word" else "json"
        name = f"activity-{export_id}-v{job.version}-{version}.{extension}"
        db.commit()
    return Response(
        content,
        media_type=_MIME[format_name],
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "private, no-store",
        },
    )
