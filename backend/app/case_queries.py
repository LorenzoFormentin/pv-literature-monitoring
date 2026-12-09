"""Read-only queries behind the Adverse events lists (plan 9.1, ticket T17, ADR 0016).

Filters, search and sorting only use the lists below: nothing from the request becomes a column
or an expression. The lists show what the Figma shows and no patient data other than the active
substance and the reported term of the event.
"""

import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from sqlalchemy import (
    ARRAY,
    ColumnElement,
    Select,
    Text,
    case,
    cast,
    distinct,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy.orm import Session

from agent.priority_registry import PriorityRules, active_rules
from app.duplicate_rules import clinical_visible
from app.field_values import effective_value_sql
from app.models import (
    Article,
    Case,
    CaseField,
    CaseReport,
    CaseRevision,
    CaseSchema,
    Journal,
    Source,
)

STATUSES = ("to_be_reviewed", "in_progress", "approved", "excluded_rejected", "excluded_duplicate")
MAX_QUERY_LENGTH = 100
MAX_PAGE_SIZE = 100
Direction = Literal["asc", "desc"]
# "AE-0029", "ae29" and "29" all mean case 29.
_CASE_ID = re.compile(r"^(?:ae-?)?0*(\d{1,12})$", re.IGNORECASE)


@dataclass(frozen=True)
class Filters:
    q: str | None = None
    type: str | None = None
    status: tuple[str, ...] = ()  # one or more statuses; empty means any
    priority: str | None = None  # high, medium, low or not_stated
    seriousness: str | None = (
        None  # fatal_life_threatening, other_serious, not_serious or not_stated
    )
    journal_id: int | None = None
    no_journal: bool = False  # the articles with no journal
    article_id: int | None = None
    day_zero_from: date | None = None
    day_zero_to: date | None = None


def _like(column: ColumnElement[Any], q: str) -> ColumnElement[bool]:
    """A contains-match where %, _ and the backslash of the query are plain characters."""
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return column.ilike(f"%{escaped}%", escape="\\")


def _text_of(value: ColumnElement[Any]) -> ColumnElement[str]:
    """The text of a JSON string (what the model or the operator wrote)."""
    return value.op("#>>", return_type=Text)(cast(literal("{}"), ARRAY(Text)))


def _field_values(key: str):  # noqa: ANN202 - a SQLAlchemy subquery
    """case id -> the value of one field: the operator's if given, else the model's."""
    return (
        select(
            CaseField.case_id.label("case_id"),
            _text_of(effective_value_sql()).label("value"),
        )
        .join(CaseSchema, CaseSchema.id == CaseField.field_id)
        .where(CaseSchema.field_key == key)
        .subquery()
    )


def _conditions(
    f: Filters, rules: PriorityRules, *, status: bool = True
) -> list[ColumnElement[bool]]:
    found: list[ColumnElement[bool]] = [clinical_visible()]
    if f.type:
        found.append(Case.type == f.type)
    if status and f.status:
        found.append(Case.status.in_(f.status))
    # The priority is computed when read (ADR 0027): empty for a case that is no longer open.
    for column, value in ((rules.sql(), f.priority), (Case.seriousness, f.seriousness)):
        if value == "not_stated":
            found.append(column.is_(None))
        elif value:
            found.append(column == value)
    if f.journal_id is not None:
        found.append(Article.journal_id == f.journal_id)
    if f.no_journal:
        found.append(Article.journal_id.is_(None))
    if f.article_id is not None:
        found.append(Case.article_id == f.article_id)
    if f.day_zero_from:
        found.append(Case.day_zero >= f.day_zero_from)
    if f.day_zero_to:
        found.append(Case.day_zero <= f.day_zero_to)
    return found


def _search(q: str | None, extra: list[ColumnElement[Any]]) -> list[ColumnElement[bool]]:
    q = (q or "").strip()[:MAX_QUERY_LENGTH]
    if not q:
        return []
    columns = [
        Article.title,
        Article.doi,
        func.array_to_string(Article.authors, " "),
        Journal.name,
        *extra,
    ]
    matches = [_like(column, q) for column in columns]
    if match := _CASE_ID.match(q):
        matches.append(Case.id == int(match.group(1)))
    return [or_(*matches)]


def _from_cases(stmt: Select[Any]) -> Select[Any]:
    return (
        stmt.select_from(Case)
        .join(Article, Article.id == Case.article_id)
        .join(Source, Source.id == Article.source_id)
        .outerjoin(Journal, Journal.id == Article.journal_id)
    )


def _page(db: Session, stmt: Select[Any], page: int, size: int) -> tuple[list[Any], int]:
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.execute(stmt.limit(size).offset((page - 1) * size)).all()
    return list(rows), total


def _ordered(
    stmt: Select[Any],
    allowed: dict[str, ColumnElement[Any]],
    sort: str,
    direction: Direction,
    tie: ColumnElement[Any],
) -> Select[Any]:
    expression = allowed[sort]
    ordering = expression.asc() if direction == "asc" else expression.desc()
    return stmt.order_by(ordering.nulls_last(), tie)


def _statuses(row: Any) -> dict[str, int]:
    return {status: getattr(row, status) for status in STATUSES}


def _status_counts() -> list[ColumnElement[int]]:
    return [func.count().filter(Case.status == s).label(s) for s in STATUSES]


def _kind() -> list[ColumnElement[Any]]:
    """Source type and access of a group; `mixed_kinds` if its articles come from different ones."""
    pair = func.coalesce(Source.source_type, "") + "|" + func.coalesce(Source.access_type, "")
    return [
        func.min(Source.source_type).label("source_type"),
        func.min(Source.access_type).label("access_type"),
        (func.count(distinct(pair)) > 1).label("mixed_kinds"),
    ]


def status_counts(db: Session, f: Filters, *, event_view: bool = True) -> dict[str, int]:
    """Cases per status under every filter but the status itself (the tabs of the page)."""
    stmt = _from_cases(select(*_status_counts()))
    extra = []
    if event_view:
        sub, term = _field_values("active_substance"), _field_values("reported_term")
        stmt = stmt.outerjoin(sub, sub.c.case_id == Case.id).outerjoin(
            term, term.c.case_id == Case.id
        )
        extra = [sub.c.value, term.c.value, _citation_value("title"), _citation_value("doi")]
    stmt = stmt.where(*_conditions(f, active_rules(db), status=False), *_search(f.q, extra))
    return _statuses(db.execute(stmt).one())


JOURNAL_SORTS: dict[str, ColumnElement[Any]] = {
    "name": func.lower(Journal.name),
    "articles": func.count(distinct(Case.article_id)),
    "events": func.count(),
    "latest_day_zero": func.max(Case.day_zero),
    **{s: func.count().filter(Case.status == s) for s in STATUSES},
}
ARTICLE_SORTS: dict[str, ColumnElement[Any]] = {
    "title": func.lower(Article.title),
    "journal": func.lower(Journal.name),
    "year": Article.publication_year,
    "events": func.count(),
    "latest_day_zero": func.max(Case.day_zero),
}


def by_journal(db: Session, f: Filters, sort: str, direction: Direction, page: int, size: int):  # noqa: ANN201
    stmt = _from_cases(
        select(
            Article.journal_id,
            Journal.name,
            func.count(distinct(Case.article_id)).label("articles"),
            func.count().label("events"),
            func.max(Case.day_zero).label("latest_day_zero"),
            *_status_counts(),
            *_kind(),
        )
    )
    stmt = stmt.where(*_conditions(f, active_rules(db)), *_search(f.q, [])).group_by(
        Article.journal_id, Journal.name
    )
    stmt = _ordered(stmt, JOURNAL_SORTS, sort, direction, func.lower(Journal.name))
    rows, total = _page(db, stmt, page, size)
    return rows, total


def by_article(db: Session, f: Filters, sort: str, direction: Direction, page: int, size: int):  # noqa: ANN201
    stmt = _from_cases(
        select(
            Article.id.label("article_id"),
            Article.title,
            Article.authors,
            Article.publication_year,
            Article.journal_id,
            Journal.name.label("journal_name"),
            func.count().label("events"),
            func.max(Case.day_zero).label("latest_day_zero"),
            *_status_counts(),
        )
    )
    stmt = stmt.where(*_conditions(f, active_rules(db)), *_search(f.q, [])).group_by(
        Article.id, Journal.name
    )
    stmt = _ordered(stmt, ARTICLE_SORTS, sort, direction, Article.id)
    return _page(db, stmt, page, size)


def available_report_id() -> ColumnElement[int]:
    return (
        select(CaseReport.id)
        .where(CaseReport.case_id == Case.id, CaseReport.state == "available")
        .order_by(CaseReport.version.desc())
        .limit(1)
        .correlate(Case)
        .scalar_subquery()
    )


def _citation_value(key: str) -> ColumnElement[str]:
    return (
        select(CaseRevision.snapshot["citation"][key].astext)
        .where(CaseRevision.case_id == Case.id)
        .order_by(CaseRevision.version.desc())
        .limit(1)
        .correlate(Case)
        .scalar_subquery()
    )


def by_event(db: Session, f: Filters, sort: str, direction: Direction, page: int, size: int):  # noqa: ANN201
    # One statement: the two field values come from sub-selects joined to the cases, not per row.
    sub, term = _field_values("active_substance"), _field_values("reported_term")
    rules = active_rules(db)
    priority = rules.sql()
    title = _citation_value("title")
    revised_doi = _citation_value("doi")
    sorts: dict[str, ColumnElement[Any]] = {
        "id": Case.id,
        "event": func.lower(sub.c.value),
        "type": Case.type,
        "status": Case.status,
        "priority": case(
            (priority == "high", 0), (priority == "medium", 1), (priority == "low", 2), else_=3
        ),
        "seriousness": case(
            (Case.seriousness == "fatal_life_threatening", 0),
            (Case.seriousness == "other_serious", 1),
            (Case.seriousness == "not_serious", 2),
            else_=3,
        ),
        "day_zero": Case.day_zero,
    }
    stmt = _from_cases(
        select(
            Case.id,
            Case.article_id,
            func.coalesce(title, Article.title).label("title"),
            Article.title.label("article_original_title"),
            available_report_id().label("report_id"),
            Article.journal_id,
            Journal.name.label("journal_name"),
            Source.source_type,
            Source.access_type,
            sub.c.value.label("substance"),
            term.c.value.label("event"),
            Case.type,
            Case.status,
            priority.label("priority"),
            Case.seriousness,
            Case.day_zero,
        )
    )
    stmt = stmt.outerjoin(sub, sub.c.case_id == Case.id).outerjoin(term, term.c.case_id == Case.id)
    stmt = stmt.where(
        *_conditions(f, rules), *_search(f.q, [sub.c.value, term.c.value, title, revised_doi])
    )
    stmt = _ordered(stmt, sorts, sort, direction, Case.id)
    return _page(db, stmt, page, size)


def statuses_of(row: Any) -> dict[str, int]:
    return _statuses(row)
