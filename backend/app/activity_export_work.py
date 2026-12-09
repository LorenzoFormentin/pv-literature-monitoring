"""PostgreSQL claims, fencing and bounded retry for one export operation."""

from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.activity_capture import capture
from app.activity_export_requests import ExportRequestError
from app.activity_files import publish
from app.activity_render import RENDERER_VERSION, SCHEMA_VERSION, SnapshotDocument, document_bytes
from app.audit import Action, Event, record_event
from app.config import Settings
from app.db import get_session
from app.models import ActivityExport, ActivityExportArtifact, ActivityExportSnapshot

MAX_ATTEMPTS = 3
_LEASE = timedelta(minutes=2)
_BACKOFF = timedelta(seconds=30)


def _time(db: Session) -> datetime:
    result = db.scalar(select(func.clock_timestamp()))
    assert result is not None
    return result


def _event(
    db: Session,
    action: Action,
    export_id: int,
    state: str,
    artifact: ActivityExportArtifact | None = None,
) -> None:
    details = {"state": state}
    if artifact is not None:
        details |= {"format": artifact.format, "artifact_version": artifact.version}
    record_event(
        db,
        Event(
            action=action,
            actor_type="system",
            entity_id=str(export_id),
            new_value=details,
        ),
    )


def _capture_failure(
    db: Session,
    job: ActivityExport,
    now: datetime,
    *,
    terminal: bool,
    code: str = "capture_failed",
) -> None:
    job.state = "failed" if terminal else "pending"
    job.failure_code = code if terminal else None
    job.lease = None
    job.available_at = now + _BACKOFF
    _event(
        db, Action.EXPORT_FAILED if terminal else Action.EXPORT_ATTEMPT_FAILED, job.id, job.state
    )


def _process_capture(settings: Settings) -> bool:
    with get_session() as db:
        now = _time(db)
        job = db.scalar(
            select(ActivityExport)
            .where(
                ActivityExport.state.in_(("pending", "capturing")),
                ActivityExport.available_at <= now,
            )
            .order_by(ActivityExport.available_at, ActivityExport.id)
            .limit(1)
            .with_for_update(skip_locked=True, key_share=True)
        )
        if job is None:
            return False
        if job.attempts >= MAX_ATTEMPTS:
            _capture_failure(db, job, now, terminal=True)
            db.commit()
            return True
        job.state, job.lease, job.available_at = "capturing", uuid4().hex, now + _LEASE
        job.attempts += 1
        export_id, token = job.id, job.lease
        db.commit()
    try:
        with get_session() as db:
            capture(
                db,
                export_id,
                expected_lease=token,
                max_rows=settings.activity_export_max_rows,
                max_bytes=settings.activity_export_max_snapshot_bytes,
                timeout_ms=settings.activity_export_capture_timeout_ms,
            )
            _event(db, Action.EXPORT_CAPTURED, export_id, "captured")
            db.commit()
    except Exception as error:
        code = "capture_failed"
        if isinstance(error, ExportRequestError) and error.code in {
            "snapshot_byte_limit",
            "snapshot_row_limit",
            "projection_unavailable",
        }:
            code = error.code
        elif isinstance(error, DBAPIError) and getattr(error.orig, "sqlstate", None) == "25P04":
            code = "capture_timeout"
        with get_session() as db:
            job = db.get(ActivityExport, export_id, with_for_update={"key_share": True})
            now = _time(db)
            if job is not None and job.lease == token and job.available_at > now:
                _capture_failure(
                    db,
                    job,
                    now,
                    terminal=(
                        job.attempts >= MAX_ATTEMPTS or isinstance(error, ExportRequestError)
                    ),
                    code=code,
                )
                db.commit()
    return True


def _artifact_failure(
    db: Session, row: ActivityExportArtifact, now: datetime, *, terminal: bool
) -> None:
    row.state = "failed" if terminal else "pending"
    row.attempt_token, row.lease_until, row.available_at = None, None, now + _BACKOFF
    _event(
        db,
        Action.EXPORT_FAILED if terminal else Action.EXPORT_ATTEMPT_FAILED,
        row.snapshot_id,
        row.state,
        row,
    )


def _process_artifact(settings: Settings) -> bool:
    with get_session() as db:
        now = _time(db)
        row = db.scalar(
            select(ActivityExportArtifact)
            .where(
                ActivityExportArtifact.state.in_(("pending", "generating")),
                ActivityExportArtifact.available_at <= now,
                or_(
                    ActivityExportArtifact.state == "pending",
                    ActivityExportArtifact.lease_until <= now,
                ),
            )
            .order_by(ActivityExportArtifact.available_at, ActivityExportArtifact.id)
            .limit(1)
            .with_for_update(skip_locked=True, key_share=True)
        )
        if row is None:
            return False
        if row.attempts >= MAX_ATTEMPTS:
            _artifact_failure(db, row, now, terminal=True)
            db.commit()
            return True
        row.state, row.attempt_token, row.lease_until = "generating", uuid4().hex, now + _LEASE
        row.available_at = row.lease_until
        row.attempts += 1
        row_id, token, format_name = row.id, row.attempt_token, row.format
        payload = db.get_one(ActivityExportSnapshot, row.snapshot_id).payload
        compatible = (
            row.renderer_version == RENDERER_VERSION and row.schema_version == SCHEMA_VERSION
        )
        db.commit()
    try:
        if not compatible:
            raise ExportRequestError("renderer_unavailable")
        data = document_bytes(SnapshotDocument.model_validate(payload), format_name)
        metadata = publish(settings.storage_path, format_name, data)
    except Exception as error:
        with get_session() as db:
            row = db.get(ActivityExportArtifact, row_id, with_for_update={"key_share": True})
            now = _time(db)
            if row is not None and row.attempt_token == token and row.lease_until > now:
                _artifact_failure(
                    db,
                    row,
                    now,
                    terminal=(
                        row.attempts >= MAX_ATTEMPTS or isinstance(error, ExportRequestError)
                    ),
                )
                db.commit()
        return True
    with get_session() as db:
        row = db.get(ActivityExportArtifact, row_id, with_for_update={"key_share": True})
        if row is not None and row.attempt_token == token and row.lease_until > _time(db):
            row.storage_key, row.size, row.sha256 = metadata
            row.state, row.attempt_token, row.lease_until = "available", None, None
            _event(db, Action.EXPORT_PUBLISHED, row.snapshot_id, row.state, row)
            db.commit()
    return True


def poll(settings: Settings) -> bool:
    """Run at most one capture and one artifact per poll on the existing worker."""
    captured = _process_capture(settings)
    published = _process_artifact(settings)
    return captured or published
