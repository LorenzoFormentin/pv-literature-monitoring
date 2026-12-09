"""Materialize a bounded, role-scoped activity snapshot from one PostgreSQL view."""

import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.activity_export_requests import ExportRequestError
from app.activity_policy import PROJECTION_VERSION
from app.activity_routes import Filters, activity_page, activity_run_detail
from app.auth import SessionInfo
from app.models import ActivityExport, ActivityExportArtifact, ActivityExportSnapshot


def _encoded_size(data: object) -> int:
    return len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())


def capture(
    db: Session,
    export_id: int,
    *,
    max_rows: int,
    max_bytes: int,
    timeout_ms: int,
    expected_lease: str | None = None,
) -> ActivityExportSnapshot:
    """Use a fresh session per capture. The caller commits the capture and associated audit."""
    if db.in_transaction():
        raise RuntimeError("Activity capture requires a fresh session")
    db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    # One transaction-wide server budget includes all projection pages.
    db.execute(select(func.set_config("transaction_timeout", str(timeout_ms), True)))
    captured_at = db.scalar(select(func.clock_timestamp()))
    assert captured_at is not None
    job = db.get(ActivityExport, export_id, with_for_update={"key_share": True})
    if job is None:
        raise ExportRequestError("export_missing")
    existing = db.get(ActivityExportSnapshot, export_id)
    if existing is not None:
        if expected_lease is not None:
            raise ExportRequestError("capture_lease_changed")
        return existing
    if job.projection_version != PROJECTION_VERSION:
        raise ExportRequestError("projection_unavailable")
    if job.state not in ("pending", "capturing"):
        raise ExportRequestError("capture_not_pending")
    if job.lease != expected_lease:
        raise ExportRequestError("capture_lease_changed")
    reader = SessionInfo(role=job.role)
    filters = Filters.model_validate(
        job.filters | {"start": job.range_start, "end": job.range_end, "cursor": None}
    )
    # Internal bounded batch; HTTP cursors keep their public page limit.
    filters = filters.model_copy(update={"limit": min(500, max_rows + 1)})
    # Keep search text and raw identifier inputs in the request only. They are
    # not verified references and may contain information outside the export policy.
    filter_summary = {
        key: True if key in {"q", "resource_id", "run_id", "category", "result"} else value
        for key, value in filters.model_dump(mode="json", exclude_none=True).items()
        if key not in {"start", "end", "cursor", "limit"}
    }
    run = (
        activity_run_detail(db, job.run_id, reader, "export").model_dump(mode="json")
        if job.run_id is not None
        else None
    )
    payload = {
        "schema_version": 2,
        "projection_version": PROJECTION_VERSION,
        "snapshot_id": export_id,
        "captured_at": captured_at.isoformat(),
        "scope": {
            "kind": job.scope,
            "role": job.role,
            "version": job.version,
            "requested_at": job.requested_at.isoformat(),
            "start": job.range_start.isoformat() if job.range_start else None,
            "end": job.range_end.isoformat() if job.range_end else None,
            "filters": filter_summary,
        },
        "coverage": {"channel": "export", "event_time": "insertion", "time_zone": "UTC"},
        "run": run,
        "events": [],
    }
    byte_count = _encoded_size(payload)
    if byte_count > max_bytes:
        raise ExportRequestError("snapshot_byte_limit")
    events = payload["events"]
    while True:
        page = activity_page(reader, filters, job.run_id, channel="export", session=db)
        if len(events) + len(page.items) > max_rows:
            raise ExportRequestError("snapshot_row_limit")
        for item in page.items:
            projected = item.model_dump(mode="json", exclude={"pending_pair_id"})
            byte_count += _encoded_size(projected) + bool(events)
            if byte_count > max_bytes:
                raise ExportRequestError("snapshot_byte_limit")
            events.append(projected)
        if not page.next_cursor:
            break
        filters = filters.model_copy(update={"cursor": page.next_cursor})
    if expected_lease is not None and db.scalar(select(func.clock_timestamp())) >= job.available_at:
        raise ExportRequestError("capture_lease_expired")
    snapshot = ActivityExportSnapshot(
        export_id=export_id,
        captured_at=captured_at,
        payload=payload,
        row_count=len(events),
        byte_count=byte_count,
    )
    db.add(snapshot)
    job.state, job.lease = "captured", None
    db.flush()
    for format_name in ("word", "json") if job.scope == "run" else ("word",):
        db.add(
            ActivityExportArtifact(
                snapshot_id=export_id,
                format=format_name,
                version=1,
                renderer_version=2,
                schema_version=2,
            )
        )
    db.flush()
    return snapshot
