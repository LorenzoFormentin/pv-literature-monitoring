"""Read the current clinical sheet without creating a revision."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, JsonValue
from sqlalchemy import select
from sqlalchemy.orm import Session

from agent.case_schema import FieldDefinition, load_fields
from app.approval_coverage import synthetic_approval_enabled
from app.case_detail import ArticleInfo, CaseInfo, load_detail
from app.config import Settings
from app.duplicate_rules import OPEN_CASE_STATES
from app.field_values import correction_state, effective_value
from app.models import Case, CaseField, CaseRevision, CorrectionState


class DraftField(BaseModel):
    key: str
    definition: FieldDefinition
    ai_value: JsonValue = None
    ai_passage: JsonValue = None
    ai_model: str | None = None
    ai_prompt_version: str | None = None
    correction: CorrectionState = "inherit"
    operator_value: JsonValue = None
    operator_passage: JsonValue = None
    value: JsonValue = None


class DraftCitation(BaseModel):
    title: str | None
    authors: list[str] | None
    journal: str | None
    year: int | None
    volume: str | None
    pages: str | None
    doi: str | None
    citation_url: str | None

    @classmethod
    def from_article(cls, article: ArticleInfo) -> "DraftCitation":
        return cls(
            title=article.title,
            authors=article.authors,
            journal=article.journal_name,
            year=article.year,
            volume=article.volume,
            pages=article.pages,
            doi=article.doi,
            citation_url=article.url,
        )


class DraftContent(BaseModel):
    fields: list[DraftField]
    citation: DraftCitation
    citation_original: DraftCitation
    schema_origin: Literal["available_definitions"]


class ClinicalDraft(DraftContent):
    case: CaseInfo
    article: ArticleInfo
    schema_version: str
    version: int
    saved_at: datetime | None
    can_approve: bool


def load_draft(db: Session, case_id: int) -> ClinicalDraft | None:
    detail = load_detail(db, case_id, operative=True)
    if detail is None or detail.case.status not in OPEN_CASE_STATES:
        return None
    fixture = db.scalar(select(Case.synthetic_fixture).where(Case.id == case_id))
    can_approve = bool(fixture) and synthetic_approval_enabled(Settings())

    revision = db.scalar(
        select(CaseRevision)
        .where(CaseRevision.case_id == case_id)
        .order_by(CaseRevision.version.desc())
        .limit(1)
    )
    if revision is not None:
        return ClinicalDraft(
            **DraftContent.model_validate(revision.snapshot).model_dump(),
            case=detail.case,
            article=detail.article,
            schema_version=revision.schema_version,
            version=revision.version,
            saved_at=revision.created_at,
            can_approve=can_approve,
        )

    schema = load_fields(db)
    stored = {
        row.field_id: row
        for row in db.scalars(select(CaseField).where(CaseField.case_id == case_id))
    }
    fields = []
    for field in schema.fields:
        row = stored.get(field.id)
        data = DraftField(key=field.key, definition=field.definition)
        if row is not None:
            data.ai_value = row.ai_value
            data.ai_passage = row.passage
            data.ai_model = row.model
            data.ai_prompt_version = row.prompt_version
            data.correction = correction_state(row.correction_state, row.operator_value)
            data.operator_value = row.operator_value
            data.operator_passage = row.operator_passage
            data.value = effective_value(row.correction_state, row.operator_value, row.ai_value)
        fields.append(data)
    citation = DraftCitation.from_article(detail.article)
    return ClinicalDraft(
        case=detail.case,
        article=detail.article,
        fields=fields,
        citation=citation,
        citation_original=citation,
        schema_version=schema.version,
        schema_origin="available_definitions",
        version=0,
        saved_at=None,
        can_approve=can_approve,
    )
