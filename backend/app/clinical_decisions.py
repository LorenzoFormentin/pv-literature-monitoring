"""Terminal clinical decisions on versioned case sheets."""

import hashlib
import hmac
from datetime import datetime
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from agent.priority_registry import active_rules
from app.approval_coverage import coverage_token, describe_coverage, synthetic_approval_enabled
from app.audit import Action, Event, record_event
from app.auth import Role
from app.clinical_draft import DraftContent, load_draft
from app.clinical_edits import DraftEdit, save_draft
from app.config import Settings
from app.duplicate_decisions import wake_pauses_for_approval, wake_pauses_for_rejection
from app.duplicate_rules import CLINICAL_RULE_VERSION, OPEN_CASE_STATES, clinical_blocked
from app.models import Case, CaseReport, CaseRevision, ClinicalDecision
from app.notification_work import enqueue as enqueue_notification
from app.word_template import TEMPLATE_VERSION, template_digest

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Rejection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: Annotated[int, Field(ge=0, strict=True)]
    reason: Reason

    @field_validator("reason")
    @classmethod
    def database_text(cls, value: str) -> str:
        if "\x00" in value or any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise ValueError("Invalid reason text")
        return value


class ClinicalDecisionResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    case_id: int
    version: int
    outcome: Literal["approved", "excluded_rejected"]
    previous_status: str
    actor_role: Role
    created_at: datetime


class Approval(DraftEdit):
    justification: Reason
    attested: Literal[True]
    coverage_token: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None

    _validate_justification = field_validator("justification")(Rejection.database_text.__func__)


def approve_case(
    db: Session, case_id: int, role: Role, key: str, request: Approval, settings: Settings
) -> ClinicalDecisionResult:
    if not synthetic_approval_enabled(settings):
        raise HTTPException(403, {"code": "synthetic_approval_disabled"})
    case = db.scalar(select(Case).where(Case.id == case_id).with_for_update(key_share=True))
    if case is None:
        raise HTTPException(404, "Case not found")
    if not case.synthetic_fixture:
        raise HTTPException(403, {"code": "synthetic_fixture_required"})
    digest = hashlib.sha256(request.model_dump_json().encode()).hexdigest()
    existing = db.get(ClinicalDecision, case_id)
    if existing is not None and existing.key == key and existing.actor_role == role:
        if existing.request_hash != digest or existing.outcome != "approved":
            raise HTTPException(409, {"code": "idempotency_conflict"})
        return ClinicalDecisionResult.model_validate(existing)
    previous_status = case.status
    draft = save_draft(
        db,
        case_id,
        role,
        f"approve:{key}",
        DraftEdit.model_validate(
            request.model_dump(
                exclude={"justification", "attested", "coverage_token"}, exclude_unset=True
            )
        ),
        for_approval=True,
    )
    coverage = describe_coverage(db, case_id, case.article_id, settings)
    sheet = DraftContent.model_validate(draft.model_dump())
    coverage["sheet_version"] = draft.version
    coverage["schema_version"] = draft.schema_version
    expected = coverage_token(
        settings,
        case_id,
        role,
        request.model_dump(mode="json", exclude={"coverage_token"}),
        {
            **coverage,
            "sheet_fingerprint": hashlib.sha256(sheet.model_dump_json().encode()).hexdigest(),
        },
    )
    if not request.coverage_token or not hmac.compare_digest(request.coverage_token, expected):
        raise HTTPException(
            409, {"code": "coverage_changed", "coverage": coverage, "coverage_token": expected}
        )
    case.status = "approved"
    decision = ClinicalDecision(
        case_id=case_id,
        version=draft.version,
        previous_status=previous_status,
        outcome="approved",
        actor_role=role,
        reason=request.justification,
        key=key,
        request_hash=digest,
        facts={
            "attested": True,
            "coverage_acknowledged": True,
            "coverage": coverage,
            "duplicate_review_rule": CLINICAL_RULE_VERSION,
            "seriousness": case.seriousness,
            "priority": case.priority,
            "priority_rules": active_rules(db).version,
            "day_zero": case.day_zero.isoformat(),
        },
    )
    db.add(decision)
    db.flush()
    report = CaseReport(
        case_id=case_id, template_version=TEMPLATE_VERSION, template_digest=template_digest()
    )
    db.add(report)
    db.flush()
    record_event(
        db,
        Event(
            action=Action.CASE_CLINICALLY_APPROVED,
            actor_type="user",
            actor_role=role,
            case_id=case_id,
            article_id=case.article_id,
            old_value={"status": previous_status},
            new_value={"status": "approved", "version": draft.version, "report_id": report.id},
        ),
    )
    wake_pauses_for_approval(db, case_id)
    enqueue_notification(db, "reconcile_peers", case_id)
    return ClinicalDecisionResult.model_validate(decision)


def reject_case(
    db: Session, case_id: int, role: Role, key: str, request: Rejection
) -> ClinicalDecisionResult:
    case = db.scalar(select(Case).where(Case.id == case_id).with_for_update(key_share=True))
    if case is None:
        raise HTTPException(404, "Case not found")
    digest = hashlib.sha256(request.model_dump_json().encode()).hexdigest()
    existing = db.get(ClinicalDecision, case_id)
    if existing is not None and existing.key == key and existing.actor_role == role:
        if existing.request_hash != digest or existing.outcome != "excluded_rejected":
            raise HTTPException(409, {"code": "idempotency_conflict"})
        return ClinicalDecisionResult.model_validate(existing)
    if case.status not in OPEN_CASE_STATES:
        raise HTTPException(409, {"code": "terminal_state"})
    if db.scalar(select(clinical_blocked()).select_from(Case).where(Case.id == case_id)):
        raise HTTPException(409, {"code": "duplicate_review_blocked"})

    draft = load_draft(db, case_id)
    if draft is None:
        raise HTTPException(404, "Case not found")
    if draft.version != request.expected_version:
        raise HTTPException(409, {"code": "stale_version"})
    version = draft.version
    if not version:
        version = 1
        db.add(
            CaseRevision(
                case_id=case_id,
                version=version,
                schema_version=draft.schema_version,
                actor_role=role,
                snapshot=DraftContent.model_validate(draft.model_dump()).model_dump(mode="json"),
            )
        )
        db.flush()
    previous_status = case.status
    case.status = "excluded_rejected"
    case.rejection_reason = request.reason
    decision = ClinicalDecision(
        case_id=case_id,
        version=version,
        outcome=case.status,
        previous_status=previous_status,
        actor_role=role,
        reason=request.reason,
        key=key,
        request_hash=digest,
        facts={"duplicate_review_rule": CLINICAL_RULE_VERSION},
    )
    db.add(decision)
    record_event(
        db,
        Event(
            action=Action.CASE_CLINICALLY_REJECTED,
            actor_type="user",
            actor_role=role,
            case_id=case.id,
            article_id=case.article_id,
            old_value={"status": previous_status},
            new_value={"status": case.status, "decision_case_id": case.id, "version": version},
        ),
    )
    wake_pauses_for_rejection(db, case_id)
    enqueue_notification(db, "reconcile_peers", case_id)
    return ClinicalDecisionResult.model_validate(decision)
