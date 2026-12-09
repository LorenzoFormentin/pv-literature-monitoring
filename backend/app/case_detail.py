"""The detail of one case: article, fields with their passages, screening (ticket T18, ADR 0017).

Read-only and with no audit event. The values of the fields are patient data: they go to the
signed-in operator and never to a log or an error message.
"""

import json
from datetime import date, datetime
from typing import Any, Literal
from urllib.parse import quote

from pydantic import BaseModel
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from agent.case_schema import SERIOUSNESS_LEVELS
from agent.priority_registry import active_rules
from app.case_queries import available_report_id
from app.duplicate_rules import clinical_visible
from app.field_values import correction_state, effective_value
from app.models import Article, Case, CaseField, CaseSchema, Journal, ScreeningResult, Source

SERIOUSNESS_KEY = (
    "seriousness"  # also a column of `cases`: the field is the source of truth (ADR 0015)
)
MAX_URL_LENGTH = 2000
DOI_PREFIXES = ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/")


class ArticleInfo(BaseModel):
    id: int
    title: str
    authors: list[str]
    year: int | None
    volume: str | None  # the issue is not stored (TODO(info-mancante))
    pages: str | None
    doi: str | None
    doi_url: str | None  # only for a DOI that starts with 10.
    url: str | None  # the page of the article at the source, only if it is an http(s) address
    discovered_at: datetime
    journal_id: int | None
    journal_name: str | None
    source_name: str
    source_type: str | None
    access_type: str | None


class FieldInfo(BaseModel):
    key: str
    label: str
    section: str
    value: str | None  # the operator's value if there is one, else the model's; None: not reported
    edited: bool  # the operator changed the value of the model
    ai_value: str | None  # the model's value, only when it was edited
    proposal: bool  # a proposal of the model, not written in the article (the MedDRA term)
    passages: list[int]  # numbers of the passages below


class PassageInfo(BaseModel):
    number: int
    block_index: int
    text: str
    pages: list[int]  # empty for an HTML source: it has no pages
    used_by: list[str]  # keys of the fields that cite it


class ScreeningInfo(BaseModel):
    decision: Literal["relevant", "not_relevant", "excluded", "safety_information"]
    reason: str
    criteria_version: str
    prompt_version: str
    model: str
    created_at: datetime


class CaseInfo(BaseModel):
    id: int
    type: Literal["possible_adverse_case", "possible_duplicate"]
    status: Literal[
        "to_be_reviewed", "in_progress", "approved", "excluded_rejected", "excluded_duplicate"
    ]
    priority: Literal["high", "medium", "low"] | None
    seriousness: Literal["fatal_life_threatening", "other_serious", "not_serious"] | None
    day_zero: date
    rejection_reason: str | None
    report_id: int | None = None


class CaseDetail(BaseModel):
    case: CaseInfo
    article: ArticleInfo
    fields: list[FieldInfo]
    passages: list[PassageInfo]
    screening: ScreeningInfo | None


def safe_url(value: str | None) -> str | None:
    """An http(s) address without spaces or control characters, else None (never `javascript:`)."""
    if not value:
        return None
    value = value.strip()
    if len(value) > MAX_URL_LENGTH or any(c.isspace() or not c.isprintable() for c in value):
        return None
    return value if value.lower().startswith(("http://", "https://")) else None


def doi_of(value: str | None) -> tuple[str | None, str | None]:
    """(DOI as written without the resolver address, address to open it or None)."""
    if not value or not value.strip():
        return None, None
    doi = value.strip()
    for prefix in DOI_PREFIXES:
        if doi.lower().startswith(prefix):
            doi = doi[len(prefix) :]
    usable = doi.startswith("10.") and not any(c.isspace() or not c.isprintable() for c in doi)
    return doi, (f"https://doi.org/{quote(doi, safe='/')}" if usable else None)


def _text(value: Any) -> str | None:
    if value is None:
        return None
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _blocks(passage: Any) -> list[tuple[int, str, list[int]]]:
    """(block, text, pages) of a stored passage; anything malformed is skipped."""
    found = []
    for item in passage if isinstance(passage, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("block_index"), int):
            continue
        text = item.get("text")
        locations = item.get("locations")
        pages = sorted(
            {
                loc["page"]
                for loc in (locations if isinstance(locations, list) else [])
                if isinstance(loc, dict) and isinstance(loc.get("page"), int)
            }
        )
        if isinstance(text, str):
            found.append((item["block_index"], text, pages))
    return found


def _fields(db: Session, case_id: int) -> tuple[list[FieldInfo], list[PassageInfo]]:
    rows = db.execute(
        select(CaseSchema, CaseField).outerjoin(
            CaseField, and_(CaseField.field_id == CaseSchema.id, CaseField.case_id == case_id)
        )
    ).all()
    # A field switched off in the schema is no longer shown (cases keep its value).
    active = [(s, f) for s, f in rows if s.definition.get("active", True)]
    active.sort(key=lambda row: (row[0].definition.get("order", 0), row[0].id))

    numbers: dict[int, int] = {}
    passages: dict[int, PassageInfo] = {}
    fields = []
    for schema, stored in active:
        definition = schema.definition
        current = None if stored is None else stored.operator_value
        ai = None if stored is None else stored.ai_value
        correction = None if stored is None else stored.correction_state
        state = correction_state(correction, current)
        value = _text(effective_value(correction, current, ai))
        passage = None
        if stored and value is not None:
            passage = stored.passage if correction in (None, "inherit") else stored.operator_passage
        cited: list[int] = []
        for block, text, pages in _blocks(passage):
            if block not in numbers:
                numbers[block] = len(numbers) + 1
                passages[block] = PassageInfo(
                    number=numbers[block], block_index=block, text=text, pages=pages, used_by=[]
                )
            if numbers[block] not in cited:
                cited.append(numbers[block])
                passages[block].used_by.append(schema.field_key)
        edited = state != "inherit" and (correction is not None or current != ai)
        fields.append(
            FieldInfo(
                key=schema.field_key,
                label=str(definition.get("label", schema.field_key)),
                section=str(definition.get("section", "")),
                value=value,
                edited=edited,
                ai_value=_text(ai) if edited else None,
                proposal=bool(definition.get("derived_from")),
                passages=cited,
            )
        )
    return fields, sorted(passages.values(), key=lambda p: p.number)


def load_detail(db: Session, case_id: int, *, operative: bool = False) -> CaseDetail | None:
    stmt = (
        select(Case, Article, Journal.name, Source, available_report_id())
        .join(Article, Article.id == Case.article_id)
        .join(Source, Source.id == Article.source_id)
        .outerjoin(Journal, Journal.id == Article.journal_id)
        .where(Case.id == case_id)
    )
    if operative:
        stmt = stmt.where(clinical_visible())
    row = db.execute(stmt).first()
    if row is None:
        return None
    case, article, journal_name, source, report_id = row
    fields, passages = _fields(db, case_id)
    serious = next((f.value for f in fields if f.key == SERIOUSNESS_KEY), None)
    seriousness = serious if serious in SERIOUSNESS_LEVELS else case.seriousness
    if any(f.key == SERIOUSNESS_KEY and f.edited for f in fields) and serious is None:
        seriousness = None
    screening = db.scalars(
        select(ScreeningResult)
        .where(ScreeningResult.article_id == article.id)
        .order_by(ScreeningResult.created_at.desc(), ScreeningResult.id.desc())
        .limit(1)
    ).first()
    doi, doi_url = doi_of(article.doi)
    return CaseDetail(
        case=CaseInfo(
            id=case.id,
            type=case.type,
            status=case.status,
            priority=active_rules(db).priority_for(case.status, case.day_zero, seriousness),
            seriousness=seriousness,
            day_zero=case.day_zero,
            rejection_reason=case.rejection_reason if case.status == "excluded_rejected" else None,
            report_id=report_id,
        ),
        article=ArticleInfo(
            id=article.id,
            title=article.title,
            authors=article.authors or [],
            year=article.publication_year,
            volume=article.volume,
            pages=article.pages,
            doi=doi,
            doi_url=doi_url,
            url=safe_url(article.url),
            discovered_at=article.discovered_at,
            journal_id=article.journal_id,
            journal_name=journal_name,
            source_name=source.name,
            source_type=source.source_type,
            access_type=source.access_type,
        ),
        fields=fields,
        passages=passages,
        screening=ScreeningInfo.model_validate(screening, from_attributes=True)
        if screening
        else None,
    )
