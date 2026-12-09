"""Transactional draft edits. The caller owns the transaction."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, JsonValue
from sqlalchemy import select
from sqlalchemy.orm import Session

from agent.case_schema import SERIOUSNESS_LEVELS
from agent.case_similarity import PARAMETERS, Catalog, Policy, input_identity, load_policy
from agent.indexing import case_document_values, case_preprocessing
from agent.priority_registry import active_rules
from app.audit import Action, Event, record_event
from app.case_detail import safe_url
from app.clinical_draft import ClinicalDraft, DraftCitation, DraftContent, DraftField, load_draft
from app.duplicate_rules import OPEN_CASE_STATES, clinical_blocked
from app.field_values import effective_value
from app.indexing_jobs import enqueue_case_comparison, enqueue_indexing
from app.models import (
    Case,
    CaseDedupJob,
    CaseField,
    CaseRevision,
    CaseSchema,
    CorrectionState,
    DraftRequest,
    IndexingJob,
    Product,
)
from app.notification_work import enqueue as enqueue_notification


class FieldEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: CorrectionState
    value: JsonValue = None
    passage_blocks: list[Annotated[int, Field(ge=0, strict=True)]] = Field(
        default_factory=list, max_length=50
    )


class CitationEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    title: str | None = None
    authors: list[str] | None = None
    journal: str | None = None
    year: Annotated[int, Field(ge=1, le=9999)] | None = None
    volume: str | None = None
    pages: str | None = None
    doi: str | None = None
    citation_url: str | None = None


class DraftEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: Annotated[int, Field(ge=0, strict=True)]
    fields: dict[str, FieldEdit] = Field(default_factory=dict, max_length=100)
    citation: CitationEdit = Field(default_factory=CitationEdit)
    reason: Annotated[str, Field(max_length=2000)] | None = None


def _invalid(code: str) -> HTTPException:
    return HTTPException(422, {"code": code})


def _conflict(code: str) -> HTTPException:
    return HTTPException(409, {"code": code})


def _text_valid(value: str) -> bool:
    return (
        bool(value.strip())
        and len(value) <= 4000
        and "\x00" not in value
        and all(not 0xD800 <= ord(char) <= 0xDFFF for char in value)
    )


def _edit_field(field: DraftField, edit: FieldEdit, passages: dict[int, dict]) -> None:
    value = edit.value
    if edit.state == "set":
        valid = isinstance(value, str) and _text_valid(value)
        if field.key == "active_substance" and isinstance(value, list):
            valid = 0 < len(value) <= 50 and all(
                isinstance(item, str) and _text_valid(item) for item in value
            )
        if not valid or (field.definition.values and value not in field.definition.values):
            raise _invalid("invalid_field_value")
    elif value is not None or edit.passage_blocks:
        raise _invalid("unexpected_field_value")
    if any(index not in passages for index in edit.passage_blocks):
        raise _invalid("invalid_passage_reference")
    field.correction = edit.state
    field.operator_value = value
    field.operator_passage = [passages[index] for index in sorted(set(edit.passage_blocks))] or None
    field.value = effective_value(edit.state, value, field.ai_value)


def _patch(draft: ClinicalDraft, edit: DraftEdit) -> list[str]:
    fields = {field.key: field for field in draft.fields}
    if edit.fields.keys() - fields.keys():
        raise _invalid("unknown_case_field")
    passages = {
        block["block_index"]: block
        for field in draft.fields
        for block in (field.ai_passage if isinstance(field.ai_passage, list) else [])
        if isinstance(block, dict) and type(block.get("block_index")) is int
    }
    changed = []
    for key, operation in edit.fields.items():
        before = fields[key].model_copy()
        _edit_field(fields[key], operation, passages)
        if before != fields[key]:
            changed.append(key)

    overrides = edit.citation.model_dump(exclude_unset=True)
    for value in overrides.values():
        items = value if isinstance(value, list) else [value]
        if len(items) > 100 or any(
            isinstance(item, str) and not _text_valid(item) for item in items
        ):
            raise _invalid("invalid_citation_value")
    if (url := overrides.get("citation_url")) is not None and safe_url(url) != url:
        raise _invalid("invalid_citation_url")
    draft.citation = DraftCitation.model_validate({**draft.citation.model_dump(), **overrides})
    return sorted(changed)


def _comparison_inputs(
    draft: ClinicalDraft, catalog: Catalog, policy: Policy
) -> tuple[tuple, dict]:
    values = {field.key: field.value for field in draft.fields}
    references = {}
    for field in draft.fields:
        source = "ai" if field.correction == "inherit" else "operator"
        blocks = field.ai_passage if source == "ai" else field.operator_passage
        references[field.key] = {
            "source": source,
            "passages": [
                {"block_index": block.get("block_index"), "locations": block.get("locations")}
                for block in (blocks or [])
                if isinstance(block, dict)
            ],
        }
    summary, _ = case_document_values(draft.case.id, draft.article.id, draft.case.status, values)
    substance = values.get("active_substance")
    return (summary, case_preprocessing(substance)), input_identity(
        policy, values, catalog.resolve(substance), references
    )


def _schedule(db: Session, before: ClinicalDraft, after: ClinicalDraft) -> str | None:
    catalog = Catalog(
        db.execute(select(Product.active_ingredient, Product.brand_names, Product.synonyms))
    )
    policy = load_policy()
    if not policy.active:
        # Track supported inputs while detection is inactive without enabling scoring.
        policy = policy.model_copy(update={"weights": dict.fromkeys(PARAMETERS, 1.0)})
    old_document, old_input = _comparison_inputs(before, catalog, policy)
    document, inputs = _comparison_inputs(after, catalog, policy)
    if document == old_document and inputs == old_input:
        return None

    case_id = after.case.id
    now = datetime.now(UTC)
    index = db.scalar(select(IndexingJob).where(IndexingJob.case_id == case_id).with_for_update())
    run_id = index.search_run_id if index else None
    if document != old_document:
        if index is None:
            enqueue_indexing(db, case_id=case_id, search_run_id=run_id)
        else:
            index.available_at = now
            index.completed_at = None
            index.vector_profile = None
            index.attempts = 0
            index.last_error = None
    enqueue_case_comparison(db, case_id, run_id)
    job = db.scalars(
        select(CaseDedupJob).where(CaseDedupJob.case_id == case_id).with_for_update()
    ).one()
    job.available_at = now
    job.completed_at = None
    job.attempts = 0
    job.lease = None
    job.coverage = None
    job.pending_case_ids = []
    job.outcome = "deferred"
    job.input_revision = f"sheet-{after.version + 1}"
    if document != old_document:
        job.revision = None
    return "index_and_compare" if document != old_document else "compare"


def _persist_field_edits(db: Session, case: Case, draft: ClinicalDraft, changed: list[str]) -> None:
    fields = {field.key: field for field in draft.fields}
    for key, field_id in db.execute(
        select(CaseSchema.field_key, CaseSchema.id).where(CaseSchema.field_key.in_(changed))
    ):
        value = fields[key]
        row = db.get(CaseField, (case.id, field_id))
        if row is None:
            row = CaseField(case_id=case.id, field_id=field_id)
            db.add(row)
        row.correction_state = value.correction
        row.operator_value = value.operator_value
        row.operator_passage = value.operator_passage

    if "seriousness" in changed:
        serious = fields["seriousness"].value
        case.seriousness = serious if serious in SERIOUSNESS_LEVELS else None
    if "seriousness_criterion" in changed:
        criterion = fields["seriousness_criterion"].value
        case.seriousness_criterion = criterion if isinstance(criterion, str) else None


def save_draft(
    db: Session,
    case_id: int,
    role: Literal["user", "superadmin"],
    key: str,
    edit: DraftEdit,
    *,
    for_approval: bool = False,
) -> ClinicalDraft:
    case = db.scalar(select(Case).where(Case.id == case_id).with_for_update(key_share=True))
    if case is None:
        raise HTTPException(404, "Case not found")
    if case.status not in OPEN_CASE_STATES:
        raise _conflict("terminal_state")
    if db.scalar(select(clinical_blocked()).select_from(Case).where(Case.id == case_id)):
        raise _conflict("duplicate_review_blocked")

    payload = edit.model_dump(mode="json", exclude_unset=True)
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    replay = None if for_approval else db.get(DraftRequest, (case_id, key))
    if replay is not None:
        if replay.request_hash != digest or replay.actor_role != role:
            raise _conflict("idempotency_conflict")
        return ClinicalDraft.model_validate(replay.response)

    before = load_draft(db, case_id)
    if before is None:
        raise HTTPException(404, "Case not found")
    if before.version != edit.expected_version:
        raise _conflict("stale_version")
    if edit.reason is not None and not _text_valid(edit.reason):
        raise _invalid("invalid_edit_reason")
    draft = before.model_copy(deep=True)
    changed = _patch(draft, edit)
    if changed or draft.citation != before.citation or before.version == 0:
        work = _schedule(db, before, draft) if changed else None
        _persist_field_edits(db, case, draft, changed)
        previous_status = case.status
        if not for_approval:
            case.status = "in_progress"
            draft.case.status = "in_progress"
            if previous_status != case.status:
                enqueue_notification(db, "reconcile_case", case_id)
        draft.case.seriousness = case.seriousness
        draft.case.priority = active_rules(db).priority_for(
            case.status, case.day_zero, case.seriousness
        )
        draft.version += 1
        content = DraftContent.model_validate(draft.model_dump()).model_dump(mode="json")
        revision = CaseRevision(
            case_id=case_id,
            version=draft.version,
            schema_version=draft.schema_version,
            actor_role=role,
            snapshot={**content, "edit_reason": edit.reason},
        )
        db.add(revision)
        db.flush()
        draft.saved_at = revision.created_at
        if not for_approval:
            record_event(
                db,
                Event(
                    actor_type="user",
                    actor_role=role,
                    action=Action.CASE_DRAFT_SAVED,
                    case_id=case_id,
                    article_id=case.article_id,
                    old_value={"status": previous_status, "version": before.version},
                    new_value={
                        "status": case.status,
                        "version": draft.version,
                        "fields": changed,
                        "citation": draft.citation != before.citation,
                        "scheduled_work": work,
                    },
                ),
            )
    if for_approval:
        return draft
    db.add(
        DraftRequest(
            case_id=case_id,
            key=key,
            actor_role=role,
            request_hash=digest,
            response=draft.model_dump(mode="json"),
        )
    )
    return draft
