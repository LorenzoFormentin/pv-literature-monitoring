"""Requeue one exhausted capture or replace one failed or damaged artifact."""

import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.activity_export_requests import ExportRequestError
from app.activity_export_work import _event, _time
from app.activity_files import verified_bytes
from app.activity_render import RENDERER_VERSION, SCHEMA_VERSION
from app.audit import Action
from app.config import Settings
from app.db import get_session
from app.models import ActivityExport, ActivityExportArtifact, ActivityExportSnapshot


def requeue(db: Session, export_id: int, format_name: str | None, settings: Settings) -> int:
    job = db.get(ActivityExport, export_id, with_for_update={"key_share": True})
    if job is None:
        raise ExportRequestError("export_missing")
    now = _time(db)
    if format_name is None:
        if db.get(ActivityExportSnapshot, export_id) is not None:
            raise ExportRequestError("capture_already_exists")
        if job.state != "failed" and not (job.state == "capturing" and job.available_at <= now):
            raise ExportRequestError("capture_not_recoverable")
        job.state, job.lease, job.failure_code = "pending", None, None
        job.available_at, job.attempts = now, 0
        _event(db, Action.EXPORT_REQUEUED, export_id, job.state)
        return job.version
    latest = db.scalar(
        select(ActivityExportArtifact)
        .where(
            ActivityExportArtifact.snapshot_id == export_id,
            ActivityExportArtifact.format == format_name,
        )
        .order_by(ActivityExportArtifact.version.desc())
        .limit(1)
        .with_for_update(key_share=True)
    )
    if latest is None:
        raise ExportRequestError("artifact_missing")
    if latest.renderer_version != RENDERER_VERSION or latest.schema_version != SCHEMA_VERSION:
        raise ExportRequestError("renderer_unavailable")
    if latest.state == "available":
        try:
            verified_bytes(settings.storage_path, latest)
        except OSError:
            pass
        else:
            raise ExportRequestError("artifact_intact")
    elif latest.state != "failed" and not (
        latest.state == "generating" and latest.lease_until <= now
    ):
        raise ExportRequestError("artifact_not_recoverable")
    if latest.state == "generating":
        latest.state, latest.attempt_token, latest.lease_until = "failed", None, None
        _event(db, Action.EXPORT_FAILED, export_id, latest.state, latest)
    replacement = ActivityExportArtifact(
        snapshot_id=export_id,
        format=format_name,
        version=latest.version + 1,
        replaces_version=latest.version,
        renderer_version=RENDERER_VERSION,
        schema_version=SCHEMA_VERSION,
        state="pending",
    )
    db.add(replacement)
    _event(db, Action.EXPORT_REQUEUED, export_id, replacement.state, replacement)
    return replacement.version


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export_id", type=int)
    parser.add_argument("--format", dest="format_name", choices=("word", "json"))
    args = parser.parse_args()
    if not 0 < args.export_id < 2**63:
        parser.error("Export ID is out of range")
    try:
        with get_session() as db:
            version = requeue(db, args.export_id, args.format_name, Settings())
            db.commit()
    except ExportRequestError as error:
        parser.exit(1, f"Recovery refused ({error.code})\n")
    print(f"Queued export {args.export_id}, version {version}")


if __name__ == "__main__":
    main()
