"""Durable generation and authenticated delivery of immutable case reports."""

import hashlib
import os
import re
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import Action, Event, record_event
from app.auth import Role
from app.clinical_draft import DraftContent
from app.db import get_session
from app.models import Case, CaseReport, CaseRevision, ClinicalDecision
from app.notification_work import enqueue as enqueue_notification
from app.word_template import TEMPLATE_VERSION, render, template_digest

MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MAX_ATTEMPTS = 3
MAX_SIZE = 25 * 1024 * 1024
_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _xml_safe(value):
    """Keep the stored revision exact and make legacy text representable in Word."""
    if isinstance(value, str):
        return _INVALID_XML.sub("\ufffd", value)
    if isinstance(value, list):
        return [_xml_safe(item) for item in value]
    if isinstance(value, dict):
        return {key: _xml_safe(item) for key, item in value.items()}
    return value


class ReportInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    version: int
    state: str
    template_version: str
    generated_at: datetime | None
    size: int | None
    diagnostic: str | None


class ApprovedSheet(BaseModel):
    case_id: int
    version: int
    role: Role
    approved_at: datetime
    justification: str
    sheet: DraftContent
    schema_version: str
    report: ReportInfo | None


def _approved(db: Session, case_id: int) -> ClinicalDecision:
    decision = db.scalar(
        select(ClinicalDecision)
        .join(Case, Case.id == ClinicalDecision.case_id)
        .where(
            Case.id == case_id, Case.status == "approved", ClinicalDecision.outcome == "approved"
        )
    )
    if decision is None:
        raise HTTPException(404, "Case not found")
    return decision


def approved_sheet(db: Session, case_id: int) -> ApprovedSheet:
    decision = _approved(db, case_id)
    revision = db.get_one(CaseRevision, (case_id, decision.version))
    report = db.scalar(
        select(CaseReport)
        .where(CaseReport.case_id == case_id)
        .order_by(CaseReport.version.desc())
        .limit(1)
    )
    return ApprovedSheet(
        case_id=case_id,
        version=decision.version,
        role=decision.actor_role,
        approved_at=decision.created_at,
        justification=decision.reason,
        sheet=DraftContent.model_validate(revision.snapshot),
        schema_version=revision.schema_version,
        report=ReportInfo.model_validate(report) if report else None,
    )


def get_report(db: Session, case_id: int, report_id: int) -> CaseReport:
    _approved(db, case_id)
    report = db.get(CaseReport, report_id)
    if report is None or report.case_id != case_id:
        raise HTTPException(404, "Report not found")
    return report


def _file(root: Path, key: str) -> Path:
    parent = root.resolve() / "reports"
    if not re.fullmatch(r"[1-9][0-9]*-[0-9a-f]{32}\.docx", key) or parent.is_symlink():
        raise OSError("Invalid report storage key")
    path = parent / key
    if path.is_symlink():
        raise OSError("Invalid report storage path")
    return path


def _bytes(path: Path) -> bytes:
    descriptor = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NONBLOCK", 0),
    )
    with os.fdopen(descriptor, "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise OSError("Invalid report file type")
        data = file.read(MAX_SIZE + 1)
    if not data or len(data) > MAX_SIZE:
        raise OSError("Invalid report size")
    return data


def download(db: Session, case_id: int, report_id: int, role: Role, root: Path) -> Response:
    report = get_report(db, case_id, report_id)
    if report.state != "available" or report.storage_key is None:
        raise HTTPException(409, {"code": "report_unavailable"})
    try:
        data = _bytes(_file(root, report.storage_key))
        if len(data) != report.size or hashlib.sha256(data).hexdigest() != report.sha256:
            raise OSError("Report integrity check failed")
    except OSError:
        raise HTTPException(409, {"code": "report_unavailable"}) from None
    record_event(
        db,
        Event(
            action="case.report_downloaded",
            actor_type="user",
            actor_role=role,
            case_id=case_id,
            article_id=db.get_one(Case, case_id).article_id,
            new_value={"report_id": report.id, "artifact_version": report.version},
        ),
    )
    filename = f"AE-{case_id:04d}-report-v{report.version}.docx"
    return Response(
        data,
        media_type=MIME,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )


def _record_attempt(db: Session, report: CaseReport) -> None:
    action = {
        "available": Action.CASE_REPORT_GENERATED,
        "pending": Action.CASE_REPORT_ATTEMPT_FAILED,
        "failed": Action.CASE_REPORT_FAILED,
    }[report.state]
    event = record_event(
        db,
        Event(
            action=action,
            actor_type="system",
            case_id=report.case_id,
            article_id=db.get_one(Case, report.case_id).article_id,
            new_value={"report_id": report.id, "attempt": report.attempts, "state": report.state},
        ),
    )
    if report.state == "available":
        enqueue_notification(db, "report_available", report.id, audit_event_id=event.id)
    elif report.state == "failed":
        enqueue_notification(db, "report_failed", report.id, audit_event_id=event.id)


def process_report(root: Path) -> bool:
    now = datetime.now(UTC)
    with get_session() as db:
        report = db.scalar(
            select(CaseReport)
            .where(CaseReport.available_at <= now, CaseReport.state.in_(("pending", "generating")))
            .order_by(CaseReport.available_at, CaseReport.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if report is None:
            return False
        if report.attempts >= MAX_ATTEMPTS:
            report.state = "failed"
            report.lease = None
            report.diagnostic = "attempts_exhausted"
            _record_attempt(db, report)
            db.commit()
            return True
        report.lease = lease = uuid4().hex
        report_id = report.id
        report.state = "generating"
        report.attempts += 1
        report.available_at = now + timedelta(minutes=5)
        expected_template = (report.template_version, report.template_digest)
        decision = db.get_one(ClinicalDecision, report.case_id)
        revision = db.get_one(CaseRevision, (decision.case_id, decision.version))
        snapshot = revision.snapshot
        facts = {
            "case_id": decision.case_id,
            "version": decision.version,
            "role": decision.actor_role,
            "timestamp": decision.created_at.isoformat(),
            "schema": revision.schema_version,
        }
        db.commit()

    key = f"{report_id}-{lease}.docx"
    diagnostic = None
    try:
        if expected_template != (TEMPLATE_VERSION, template_digest()):
            raise ValueError("Archived template unavailable")
        final = _file(root, key)
        final.parent.mkdir(parents=True, exist_ok=True)
        staging = final.with_suffix(".tmp")
        render(staging, _xml_safe(snapshot), _xml_safe(facts))
        data = _bytes(staging)
        os.replace(staging, final)
    except Exception as error:
        diagnostic = type(error).__name__

    with get_session() as db:
        report = db.scalar(
            select(CaseReport)
            .where(
                CaseReport.id == report_id,
                CaseReport.lease == lease,
                CaseReport.available_at > datetime.now(UTC),
            )
            .with_for_update()
        )
        if report is None:
            return True
        report.lease = None
        report.diagnostic = diagnostic
        if diagnostic is None:
            report.state = "available"
            report.storage_key = key
            report.size = len(data)
            report.sha256 = hashlib.sha256(data).hexdigest()
            report.generated_at = datetime.now(UTC)
        else:
            report.state = "pending" if report.attempts < MAX_ATTEMPTS else "failed"
            report.available_at = datetime.now(UTC) + timedelta(minutes=1)
        _record_attempt(db, report)
        db.commit()
    return True


def requeue_report(db: Session, report_id: int, root: Path) -> int:
    report = db.scalar(select(CaseReport).where(CaseReport.id == report_id).with_for_update())
    if report is None:
        raise ValueError("Report not found")
    _approved(db, report.case_id)
    if report.state in ("pending", "generating"):
        raise ValueError("The report already has pending work")
    newest = db.scalar(
        select(CaseReport.id)
        .where(CaseReport.case_id == report.case_id)
        .order_by(CaseReport.version.desc())
        .limit(1)
    )
    if newest != report.id:
        raise ValueError("Recover the latest artifact of this case")
    if report.state == "available":
        try:
            data = _bytes(_file(root, report.storage_key or ""))
        except OSError:
            data = None
        if data and len(data) == report.size and hashlib.sha256(data).hexdigest() == report.sha256:
            raise ValueError("The published artifact is intact")
        # Preserve its original metadata and prevent offering a known broken file.
        report.state, report.diagnostic = "unavailable", "integrity_check_failed"
    if report.template_version != TEMPLATE_VERSION or report.template_digest != template_digest():
        raise ValueError("The archived renderer for this report is unavailable")
    replacement = CaseReport(
        case_id=report.case_id,
        version=report.version + 1,
        template_version=report.template_version,
        template_digest=report.template_digest,
    )
    db.add(replacement)
    db.flush()
    record_event(
        db,
        Event(
            action="case.report_requeued",
            actor_type="system",
            case_id=report.case_id,
            article_id=db.get_one(Case, report.case_id).article_id,
            new_value={"previous_report_id": report.id, "report_id": replacement.id},
        ),
    )
    return replacement.id
