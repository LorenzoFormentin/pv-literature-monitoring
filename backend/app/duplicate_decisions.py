"""Duplicate review writes. The caller commits the decision and its consequences together."""

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, StringConstraints, field_validator
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from agent.article_dedup import fingerprint
from app.audit import Event, record_event
from app.auth import Role
from app.duplicate_detail import candidate_model, endpoints, view
from app.duplicate_queries import Level
from app.duplicate_rules import REVIEW_CYCLE, RULE_VERSION, clinical_blocked, incident_case
from app.models import (
    Case,
    CaseDuplicateCandidate,
    DuplicateDecision,
    DuplicateObligation,
    DuplicatePause,
)
from app.notification_work import enqueue as enqueue_notification

Justification = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]


class DecisionRequest(BaseModel):
    outcome: Literal["confirmed", "dismissed"]
    justification: Justification
    review_version: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    excluded_case_id: Annotated[int, Field(gt=0, le=2**63 - 1)] | None = None
    selected_evidence_ids: Annotated[list[str], Field(max_length=100)] = []
    presented_explanation_ids: Annotated[list[int], Field(max_length=100)] = []

    @field_validator("justification")
    @classmethod
    def require_database_text(cls, value: str) -> str:
        if "\x00" in value or any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise ValueError("Justification must be valid Unicode text without null characters")
        return value


class DecisionResult(BaseModel):
    id: int
    outcome: Literal["confirmed", "dismissed"]
    justification: str
    actor_role: Role
    created_at: datetime
    cycle: int
    review_version: str
    rule_version: str
    excluded_case_id: int | None
    retained_case_id: int | None
    transition: dict[str, Any] | None
    manifest: dict[str, Any]

    @classmethod
    def from_record(cls, decision: DuplicateDecision):  # noqa: ANN206
        return cls.model_validate(decision, from_attributes=True)


def conflict(code: str, **state) -> HTTPException:  # noqa: ANN003
    return HTTPException(409, {"code": code, **state})


def wake_pauses(db: Session, decision: DuplicateDecision, case_id: int | None) -> None:
    if decision.article_candidate_id is not None:
        match = DuplicateObligation.article_candidate_id == decision.article_candidate_id
    else:
        match = DuplicateObligation.case_candidate_id == decision.case_candidate_id
        if case_id is not None:
            incident = select(CaseDuplicateCandidate.id).where(incident_case(case_id))
            match = or_(
                match,
                DuplicateObligation.case_candidate_id.in_(incident),
                DuplicateObligation.clinical_case_id == case_id,
            )
    _wake_matching_pauses(db, match, {"decision_id": decision.id})


def wake_pauses_for_rejection(db: Session, case_id: int) -> None:
    incident = select(CaseDuplicateCandidate.id).where(incident_case(case_id))
    _wake_matching_pauses(
        db,
        or_(
            DuplicateObligation.case_candidate_id.in_(incident),
            DuplicateObligation.clinical_case_id == case_id,
        ),
        {"clinical_decision_case_id": case_id},
    )


def wake_pauses_for_approval(db: Session, case_id: int) -> None:
    _wake_matching_pauses(
        db,
        DuplicateObligation.clinical_case_id == case_id,
        {"clinical_decision_case_id": case_id},
    )


def _wake_matching_pauses(db: Session, match, details: dict[str, int]) -> None:  # noqa: ANN001
    pause_ids = select(DuplicateObligation.pause_id).where(match)
    active = list(
        db.scalars(
            select(DuplicatePause.id)
            .where(DuplicatePause.id.in_(pause_ids), DuplicatePause.completed_at.is_(None))
            .order_by(DuplicatePause.id)
            .with_for_update()
        )
    )
    if active:
        db.execute(
            update(DuplicatePause)
            .where(
                DuplicatePause.id.in_(active),
                DuplicatePause.state == "waiting",
            )
            .values(available_at=func.clock_timestamp())
        )
        for pause_id in active:
            record_event(
                db,
                Event(
                    actor_type="system",
                    action="duplicate.pause_requested",
                    entity_id=str(pause_id),
                    new_value=details,
                ),
            )


def decide(
    db: Session,
    level: Level,
    candidate_id: int,
    role: Role,
    key: str,
    body: DecisionRequest,
) -> DecisionResult:
    request_hash = fingerprint([level, candidate_id, role, body.model_dump(mode="json")])
    # Serializes replay globally, including a key reused accidentally on another pair.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 2314))))
    previous = db.scalar(select(DuplicateDecision).where(DuplicateDecision.idempotency_key == key))
    if previous:
        if previous.request_hash != request_hash:
            raise conflict("idempotency_conflict")
        return DecisionResult.from_record(previous)

    model = candidate_model(level)
    pair = db.get(model, candidate_id)
    if pair is None:
        raise HTTPException(404, "Duplicate candidate not found")
    pair_ids = endpoints(pair)
    cases: dict[int, Case] = {}
    if level == "case":
        cases = {
            item.id: item
            for item in db.scalars(
                select(Case)
                .where(Case.id.in_(pair_ids))
                .order_by(Case.id)
                .with_for_update(key_share=True)
            )
        }
    pair = db.scalars(
        select(model)
        .where(model.id == candidate_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()
    detail = view(db, level, pair)
    if detail.state != "pending":
        raise conflict("review_closed", state=detail.state, review_version=detail.review_version)
    if detail.review_version != body.review_version:
        raise conflict("review_stale", state=detail.state, review_version=detail.review_version)
    excluded_id = body.excluded_case_id
    retained_id = None
    transition = None
    if level == "case" and body.outcome == "confirmed":
        if excluded_id is None or excluded_id not in pair_ids:
            raise HTTPException(422, "Select a case in the candidate pair")
        if excluded_id not in detail.exclusion_options:
            raise conflict("case_not_eligible", exclusion_options=detail.exclusion_options)
        retained_id = next(item for item in pair_ids if item != excluded_id)
        excluded = cases[excluded_id]
        transition = {
            "previous_status": excluded.status,
            "previous_type": excluded.type,
            "status": "excluded_duplicate",
            "type": excluded.type,
        }
    elif excluded_id is not None:
        raise HTTPException(422, "A case can only be selected for a case confirmation")

    evidence = {item.id: item for item in detail.evidence}
    explanations = {
        explanation.id: {
            "evidence_id": item.id,
            "id": explanation.id,
            "prompt_version": explanation.prompt_version,
            "text": explanation.text,
            "completed_at": explanation.completed_at.isoformat()
            if explanation.completed_at is not None
            else None,
        }
        for item in evidence.values()
        if item.id in body.selected_evidence_ids
        for explanation in item.explanations
        if explanation.status == "available"
    }
    if set(body.selected_evidence_ids) - evidence.keys() or (
        set(body.presented_explanation_ids) - explanations.keys()
    ):
        raise HTTPException(422, "Unknown evidence or explanation reference")

    affected = set(pair_ids) if level == "case" else set()
    if excluded_id is not None:
        for endpoints_affected in db.execute(
            select(CaseDuplicateCandidate.case_low_id, CaseDuplicateCandidate.case_high_id).where(
                incident_case(excluded_id)
            )
        ):
            affected.update(endpoints_affected)

    def blocked() -> set[int]:
        return set(db.scalars(select(Case.id).where(Case.id.in_(affected), clinical_blocked())))

    before = blocked()
    rule_version = detail.responsibility.rule_version if detail.responsibility else RULE_VERSION
    decision = DuplicateDecision(
        article_candidate_id=candidate_id if level == "article" else None,
        case_candidate_id=candidate_id if level == "case" else None,
        cycle=REVIEW_CYCLE,
        outcome=body.outcome,
        justification=body.justification,
        actor_role=role,
        provenance="duplicates_api",
        idempotency_key=key,
        request_hash=request_hash,
        review_version=body.review_version,
        rule_version=rule_version,
        manifest={
            "responsibility": detail.responsibility.model_dump(mode="json")
            if detail.responsibility
            else None,
            "article_evidence": {
                item.id: item.model_dump(mode="json") for item in evidence.values()
            }
            if level == "article"
            else {},
            "evidence_ids": sorted(evidence),
            "selected_evidence_ids": sorted(set(body.selected_evidence_ids)),
            "presented_explanations": [
                explanations[i] for i in sorted(set(body.presented_explanation_ids))
            ],
        },
        excluded_case_id=excluded_id,
        retained_case_id=retained_id,
        transition=transition,
    )
    db.add(decision)
    if excluded_id is not None:
        cases[excluded_id].status = "excluded_duplicate"
    db.flush()
    context = {
        "decision_id": decision.id,
        "outcome": decision.outcome,
        "rule_version": rule_version,
        "review_version": body.review_version,
        "cycle": REVIEW_CYCLE,
    }
    record_event(
        db,
        Event(
            actor_type="user",
            actor_role=role,
            action="duplicate.decided",
            entity_id=f"{level}:{candidate_id}",
            search_run_id=pair.search_run_id,
            new_value=context,
        ),
    )
    if excluded_id is not None:
        assert transition is not None
        record_event(
            db,
            Event(
                actor_type="user",
                actor_role=role,
                action="case.duplicate_excluded",
                case_id=excluded_id,
                article_id=cases[excluded_id].article_id,
                search_run_id=pair.search_run_id,
                old_value={
                    "status": transition["previous_status"],
                    "type": transition["previous_type"],
                },
                new_value={
                    **context,
                    "status": transition["status"],
                    "retained_case_id": retained_id,
                },
            ),
        )
    for item in sorted(before - blocked() - {excluded_id}):
        record_event(
            db,
            Event(
                actor_type="system",
                action="case.duplicate_review_cleared",
                case_id=item,
                article_id=db.get_one(Case, item).article_id,
                new_value=context,
            ),
        )
    wake_pauses(db, decision, excluded_id)
    for case_id in sorted(affected):
        enqueue_notification(db, "reconcile_case", case_id)
    return DecisionResult.from_record(decision)
