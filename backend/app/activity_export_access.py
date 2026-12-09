"""Revalidate a historical export against the current authorized projection."""

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.activity_policy import PROJECTION_VERSION, Role
from app.activity_routes import Filters, activity_page, activity_run_detail
from app.auth import SessionInfo
from app.models import ActivityExport, ActivityExportSnapshot


def can_access(db: Session, job: ActivityExport, role: Role, *, max_scan: int) -> bool:
    if job.role != role or job.projection_version != PROJECTION_VERSION:
        return False
    snapshot = db.get(ActivityExportSnapshot, job.id)
    if snapshot is None:
        return job.state in ("pending", "capturing", "failed")
    doc = snapshot.payload
    scope = doc.get("scope")
    if (
        job.state != "captured"
        or doc.get("projection_version") != PROJECTION_VERSION
        or doc.get("snapshot_id") != job.id
        or not isinstance(scope, dict)
        or scope.get("role") != role
        or scope.get("version") != job.version
    ):
        return False
    reader = SessionInfo(role=role)
    if job.run_id is not None:
        current_run = activity_run_detail(db, job.run_id, reader, "export").model_dump(mode="json")
        # Current aggregates can contain information about resources now hidden.
        if current_run != doc.get("run"):
            return False
    raw = doc.get("events")
    if not isinstance(raw, list) or len(raw) != snapshot.row_count or len(raw) > max_scan:
        return False
    remaining = {}
    for row in raw:
        if not isinstance(row, dict) or not isinstance(row.get("reference"), str):
            return False
        remaining[row["reference"]] = row
    if len(remaining) != len(raw):
        return False
    if not remaining:
        return True
    try:
        filters = Filters.model_validate(
            job.filters
            | {"start": job.range_start, "end": job.range_end, "cursor": None, "limit": 100}
        )
    except ValidationError:
        return False
    seen = 0
    while True:
        page = activity_page(reader, filters, job.run_id, channel="export", session=db)
        for item in page.items:
            seen += 1
            if seen > max_scan:
                return False
            stored = remaining.pop(item.reference, None)
            if (
                stored is not None
                and item.model_dump(mode="json", exclude={"pending_pair_id"}) != stored
            ):
                return False
            if not remaining:
                return True
        if page.next_cursor is None:
            return False
        filters = filters.model_copy(update={"cursor": page.next_cursor})
