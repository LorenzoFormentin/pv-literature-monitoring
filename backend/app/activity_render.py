"""Versioned renderers for the authorized activity snapshot."""

from datetime import datetime
from io import BytesIO
from typing import Literal

from docx import Document
from pydantic import BaseModel, ConfigDict, Field, JsonValue

from app.activity_routes import ActivityRow, RunDetail
from app.case_reports import _xml_safe

RENDERER_VERSION = 2
SCHEMA_VERSION = 2


class SnapshotEvent(ActivityRow):
    model_config = ConfigDict(extra="forbid")

    pending_pair_id: None = Field(default=None, exclude=True)


class SnapshotScope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["run", "date_range"]
    role: Literal["user", "superadmin"]
    version: int
    requested_at: datetime
    start: datetime | None
    end: datetime | None
    filters: dict[str, JsonValue]


class SnapshotCoverage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: Literal["export"]
    event_time: Literal["insertion"]
    time_zone: Literal["UTC"]


class SnapshotDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[2]
    projection_version: int
    snapshot_id: int
    captured_at: datetime
    scope: SnapshotScope
    coverage: SnapshotCoverage
    run: RunDetail | None
    events: list[SnapshotEvent]


def _actor(event: SnapshotEvent) -> str:
    if event.actor_type == "user":
        return "Operator · Super admin" if event.actor_role == "superadmin" else "Operator · User"
    return "Agent" if event.actor_type == "agent" else "System"


def _event_section(event: SnapshotEvent, run: RunDetail | None) -> str:
    if run is None:
        return "Events in the interval"
    if event.category in {"clinical", "report"}:
        return "Clinical decisions and reports"
    if event.category in {"indexing", "duplicate"}:
        return "Indexing, deduplication and review"
    if any(link.kind == "execution" and link.run_id == run.id for link in event.relations):
        if run.finished_at is not None and event.occurred_at > run.finished_at:
            return "Execution events recorded after closure"
        return "Observed search pipeline"
    return "Related operational activity"


def document_bytes(snapshot: SnapshotDocument, format_name: str) -> bytes:
    if format_name == "json" and snapshot.scope.kind == "run":
        return (snapshot.model_dump_json(indent=2) + "\n").encode()
    if format_name != "word":
        raise ValueError("Unsupported activity artifact format")
    doc = Document()
    doc.add_heading("Literature Monitoring — Activity log", 0)
    scope = snapshot.scope
    doc.add_paragraph(
        f"Snapshot {snapshot.snapshot_id} · Export version {scope.version} · "
        f"Template {RENDERER_VERSION} · Captured {snapshot.captured_at.isoformat()}"
    )
    doc.add_paragraph(
        f"Authorized role: {scope.role}. DEV prototype with role-based attribution. "
        "Individual operator identity is unavailable. Event times describe insertion."
    )
    run = snapshot.run
    if run is not None:
        doc.add_heading(f"Search {run.id}", 1)
        termination = run.finished_at.isoformat() if run.finished_at else "Unrecorded"
        doc.add_paragraph(
            f"Started {run.started_at.isoformat()} ({run.trigger}); "
            f"finished {termination}; recorded outcome: {run.state}."
        )
        if run.requested_by:
            doc.add_paragraph(f"Requested by role: {run.requested_by}.")
        if run.closure_failure:
            doc.add_paragraph(f"Recorded error category: {run.closure_failure}.")
        doc.add_heading("Selected sources and recorded consultations", 2)
        doc.add_paragraph(", ".join(map(str, run.selected_source_ids)) or "No source IDs recorded.")
        for item in run.sources_observed:
            doc.add_paragraph(
                f"Source {item.source_id}: {item.state}; {item.consultation_count} consultations, "
                f"{item.failed_consultations} failed, {item.partial_consultations} partial."
            )
        doc.add_heading("Counts recorded at closure", 2)
        if not run.counts_recorded:
            doc.add_paragraph("Closing counts were unrecorded.")
        for name, count in sorted(run.closing_counts.items()):
            doc.add_paragraph(f"{name.replace('_', ' ').capitalize()}: {count}")
        doc.add_heading("Work observed at capture", 2)
        for work in run.work_observed:
            doc.add_paragraph(f"{work.family}: {work.active} active, {work.ended} ended.")
        for note in run.coverage_notes:
            doc.add_paragraph(note)
    else:
        doc.add_heading("Period", 1)
        doc.add_paragraph(
            f"Event time in UTC, inclusive from {scope.start}, exclusive to {scope.end}."
        )
        for key, value in sorted(scope.filters.items()):
            label = key.replace("_", " ").capitalize()
            doc.add_paragraph(
                _xml_safe(
                    f"{label} filter applied (value intentionally omitted)."
                    if value is True
                    else f"{label} filter: {value}"
                )
            )
    doc.add_heading(f"Authorized events ({len(snapshot.events)})", 1)
    sections: dict[str, list[SnapshotEvent]] = {}
    for event in snapshot.events:
        sections.setdefault(_event_section(event, run), []).append(event)
    for heading, events in sections.items():
        doc.add_heading(heading, 2)
        for event in events:
            visible_ids = (
                f"{kind} {identifier}"
                for kind, identifier in (("article", event.article_id), ("case", event.case_id))
                if identifier is not None
            )
            related = (
                f"search {rel.run_id} ({rel.kind})"
                for rel in event.relations
                if rel.run_id is not None
            )
            details = " · ".join((*visible_ids, *related))
            doc.add_paragraph(
                _xml_safe(
                    f"{event.occurred_at.isoformat()} · {_actor(event)} · {event.action} · "
                    f"{event.result or 'No classified result'}"
                    + (f" · {details}" if details else "")
                )
            )
            if event.current_report_state:
                doc.add_paragraph(f"Clinical report state observed: {event.current_report_state}.")
            if event.motivation_recorded:
                doc.add_paragraph("Motivation recorded; text omitted.")
            if any(link.kind == "unknown" for link in event.relations):
                doc.add_paragraph("Ambiguous origin; no search attribution for that relation.")
            for name, release in event.technical_releases.items():
                label = name.replace("_", " ").capitalize()
                state = (
                    "Recorded fingerprint omitted"
                    if release.state == "fingerprint_omitted"
                    else "Unavailable"
                )
                doc.add_paragraph(f"{label}: {release.release or state}.")
    output = BytesIO()
    doc.save(output)
    return output.getvalue()
