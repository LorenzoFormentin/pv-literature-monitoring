"""Read models for the two duplicate candidate stores."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import Float, String, cast, column, func, literal, or_, select, union_all
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session, aliased

from agent.priority_registry import PriorityRules, active_rules
from app.case_queries import _field_values, _like
from app.duplicate_rules import REVIEW_CYCLE, article_pending, case_pending
from app.models import (
    Article,
    AuditEvent,
    Case,
    CaseDuplicateCandidate,
    CaseDuplicateEvidence,
    DuplicateCandidate,
    DuplicateDecision,
    DuplicatePause,
    SearchRun,
    Source,
)

Level = Literal["article", "case"]
Method = Literal["article_exact", "article_semantic", "case_weighted"]


class PairRow(BaseModel):
    level: Level
    id: int
    origin_id: int
    left_id: int
    right_id: int
    left_title: str
    right_title: str
    left_substance: str | None
    left_event: str | None
    right_substance: str | None
    right_event: str | None
    # One figure for the list: field similarity or weighted score of a case pair, semantic
    # cosine of an article pair. None when nothing was computed.
    similarity: float | None
    search_run_id: int | None
    detected_at: datetime | None
    late: bool
    priority: str | None
    seriousness: str | None
    day_zero: date | None
    article_exact_criteria: list[str] | None
    article_semantic_cosine: float | None
    case_weighted_score: float | None
    # T32 (ADR 0032): equal-weight field similarity of a case pair; None for articles.
    case_field_similarity: float | None
    case_fields_compared: int | None
    case_fields_total: int | None


def detected_late(detected, run_id, origin_article_id, *correlates):  # noqa: ANN001, ANN002, ANN201
    cutoff = (
        select(DuplicatePause.id)
        .where(
            DuplicatePause.article_id == origin_article_id,
            DuplicatePause.search_run_id == run_id,
            DuplicatePause.created_at < detected,
        )
        .correlate(*correlates)
        .exists()
    )
    return or_(func.coalesce(detected > SearchRun.finished_at, False), cutoff)


def article_detected_at(candidate=DuplicateCandidate):  # noqa: ANN001, ANN201
    recorded = (
        select(func.min(AuditEvent.occurred_at))
        .where(
            AuditEvent.action == "article.duplicate_detected",
            AuditEvent.new_value["candidate_id"].astext == cast(candidate.id, String),
            AuditEvent.new_value["change"].astext == "new_pair",
        )
        .correlate(candidate)
        .scalar_subquery()
    )
    return func.coalesce(candidate.created_at, recorded)


def _decided(candidate, decision_column, outcome: str):  # noqa: ANN001, ANN202
    return (
        select(DuplicateDecision.id)
        .where(
            decision_column == candidate.id,
            DuplicateDecision.cycle == REVIEW_CYCLE,
            DuplicateDecision.outcome == outcome,
        )
        .correlate(candidate)
        .exists()
    )


def _of_case(key: str, case_id, pair):  # noqa: ANN001, ANN202
    field = _field_values(key)
    return select(field.c.value).where(field.c.case_id == case_id).correlate(pair).scalar_subquery()


def pair_rows(rules: PriorityRules, state: str = "pending"):  # noqa: ANN201
    article = DuplicateCandidate
    case = CaseDuplicateCandidate
    al, ar = aliased(Article), aliased(Article)
    cl, cr = aliased(Case), aliased(Case)
    entries = func.jsonb_each(article.evidence).table_valued(
        column("key", String), column("value", JSONB)
    )
    criteria = entries.c.value["criterion"].astext
    exact = (
        select(func.array_agg(criteria.distinct()))
        .select_from(entries)
        .where(entries.c.key.startswith("exact:"))
        .correlate(article)
        .scalar_subquery()
    )
    cosine = (
        select(cast(entries.c.value["score"].astext, Float))
        .select_from(entries)
        .where(entries.c.key.startswith("semantic:"))
        .order_by(
            entries.c.value["recorded_at"].astext.desc().nulls_last(),
            entries.c.key,
        )
        .limit(1)
        .correlate(article)
        .scalar_subquery()
    )
    weighted = (
        select(cast(CaseDuplicateEvidence.details["score"].astext, Float))
        .where(CaseDuplicateEvidence.candidate_id == case.id)
        .order_by(CaseDuplicateEvidence.id.desc())
        .limit(1)
        .correlate(case)
        .scalar_subquery()
    )

    def columns(level, pair, left, right, detected, origin_article):  # noqa: ANN001, ANN202
        return (
            literal(level).label("level"),
            pair.id.label("id"),
            (pair.origin_article_id if level == "article" else pair.origin_case_id).label(
                "origin_id"
            ),
            left.label("left_id"),
            right.label("right_id"),
            al.title.label("left_title"),
            ar.title.label("right_title"),
            pair.search_run_id,
            detected.label("detected_at"),
            detected_late(detected, pair.search_run_id, origin_article, pair, Case).label("late"),
            al.source_id.label("left_source_id"),
            ar.source_id.label("right_source_id"),
        )

    article_rows = (
        select(
            *columns(
                "article",
                article,
                article.article_low_id,
                article.article_high_id,
                article_detected_at(),
                article.origin_article_id,
            ),
            literal(None).label("left_substance"),
            literal(None).label("left_event"),
            literal(None).label("right_substance"),
            literal(None).label("right_event"),
            cosine.label("similarity"),
            literal(None).label("priority"),
            literal(None).label("seriousness"),
            literal(None).label("day_zero"),
            exact.label("article_exact_criteria"),
            cosine.label("article_semantic_cosine"),
            literal(None).label("case_weighted_score"),
            literal(None).label("case_field_similarity"),
            literal(None).label("case_fields_compared"),
            literal(None).label("case_fields_total"),
        )
        .select_from(article)
        .join(al, al.id == article.article_low_id)
        .join(ar, ar.id == article.article_high_id)
        .outerjoin(SearchRun, SearchRun.id == article.search_run_id)
        .where(
            article_pending()
            if state == "pending"
            else _decided(article, DuplicateDecision.article_candidate_id, state)
        )
    )
    case_rows = (
        select(
            *columns(
                "case", case, case.case_low_id, case.case_high_id, case.created_at, Case.article_id
            ),
            _of_case("active_substance", case.case_low_id, case).label("left_substance"),
            _of_case("reported_term", case.case_low_id, case).label("left_event"),
            _of_case("active_substance", case.case_high_id, case).label("right_substance"),
            _of_case("reported_term", case.case_high_id, case).label("right_event"),
            func.coalesce(case.field_similarity, weighted).label("similarity"),
            rules.sql().label("priority"),
            Case.seriousness,
            Case.day_zero,
            literal(None).label("article_exact_criteria"),
            literal(None).label("article_semantic_cosine"),
            weighted.label("case_weighted_score"),
            case.field_similarity.label("case_field_similarity"),
            case.fields_compared.label("case_fields_compared"),
            case.fields_total.label("case_fields_total"),
        )
        .select_from(case)
        .join(cl, cl.id == case.case_low_id)
        .join(cr, cr.id == case.case_high_id)
        .join(al, al.id == cl.article_id)
        .join(ar, ar.id == cr.article_id)
        .join(Case, Case.id == case.origin_case_id)
        .outerjoin(SearchRun, SearchRun.id == case.search_run_id)
        .where(
            case_pending()
            if state == "pending"
            else _decided(case, DuplicateDecision.case_candidate_id, state)
        )
    )
    return union_all(article_rows, case_rows).subquery()


def filter_pending(rules: PriorityRules, **filters: Any):  # noqa: ANN201
    rows = pair_rows(rules, filters.get("state") or "pending")
    stmt = select(rows)
    for name in ("level", "late"):
        if (value := filters.get(name)) is not None:
            stmt = stmt.where(rows.c[name] == value)
    for name in ("priority", "seriousness"):
        if value := filters.get(name):
            stmt = stmt.where(rows.c.level == "case")
            stmt = stmt.where(
                rows.c[name].is_(None) if value == "not_stated" else rows.c[name] == value
            )
    if source := filters.get("source_id"):
        stmt = stmt.where(or_(rows.c.left_source_id == source, rows.c.right_source_id == source))
    if source := (filters.get("source") or "").strip():
        sources = select(Source.id).where(_like(Source.name, source))
        stmt = stmt.where(
            or_(rows.c.left_source_id.in_(sources), rows.c.right_source_id.in_(sources))
        )
    if method := filters.get("method"):
        column_name = {
            "article_exact": "article_exact_criteria",
            "article_semantic": "article_semantic_cosine",
            "case_weighted": "case_weighted_score",
        }[method]
        stmt = stmt.where(rows.c[column_name].is_not(None))
    if case_id := filters.get("case_id"):
        stmt = stmt.where(
            rows.c.level == "case",
            or_(
                rows.c.left_id == case_id,
                rows.c.right_id == case_id,
            ),
        )
    for name, compare in (
        ("day_zero_from", rows.c.day_zero.__ge__),
        ("day_zero_to", rows.c.day_zero.__le__),
    ):
        if value := filters.get(name):
            stmt = stmt.where(compare(value))
    if q := (filters.get("q") or "").strip():
        matches = [_like(rows.c.left_title, q), _like(rows.c.right_title, q)]
        for key in ("active_substance", "reported_term"):
            field = _field_values(key)
            matches.append(
                (rows.c.level == "case")
                & select(field.c.case_id)
                .where(
                    field.c.case_id.in_((rows.c.left_id, rows.c.right_id)),
                    _like(field.c.value, q),
                )
                .correlate(rows)
                .exists()
            )
        identifier = q.lower().removeprefix("ae").lstrip("-")
        if identifier.isascii() and identifier.isdigit() and int(identifier) < 2**63:
            matches.extend(
                col == int(identifier) for col in (rows.c.id, rows.c.left_id, rows.c.right_id)
            )
        stmt = stmt.where(or_(*matches))
    return stmt.order_by(rows.c.detected_at.desc().nulls_last(), rows.c.level, rows.c.id)


class DuplicateCounts(BaseModel):
    article: int
    case: int
    pending: int
    late: int
    reviewed_with_new_evidence: int
    confirmed: int
    dismissed: int


def counts(db: Session) -> DuplicateCounts:
    rows = pair_rows(active_rules(db))
    article, case, late = db.execute(
        select(
            func.count().filter(rows.c.level == "article"),
            func.count().filter(rows.c.level == "case"),
            func.count().filter(rows.c.late),
        ).select_from(rows)
    ).one()
    decision = DuplicateDecision
    keys = func.jsonb_object_keys(DuplicateCandidate.evidence).column_valued(
        "key", joins_implicitly=True
    )
    article_new = (
        select(DuplicateCandidate.id)
        .where(
            DuplicateCandidate.id == decision.article_candidate_id,
            ~decision.manifest["evidence_ids"].has_key(keys),  # noqa: W601
        )
        .correlate(decision)
        .exists()
    )
    case_new = (
        select(CaseDuplicateEvidence.id)
        .where(
            CaseDuplicateEvidence.candidate_id == decision.case_candidate_id,
            ~decision.manifest["evidence_ids"].has_key(cast(CaseDuplicateEvidence.id, String)),  # noqa: W601
        )
        .correlate(decision)
        .exists()
    )
    signals = db.scalar(
        select(func.count()).select_from(decision).where(or_(article_new, case_new))
    )
    decided = dict(
        db.execute(
            select(decision.outcome, func.count())
            .where(decision.cycle == REVIEW_CYCLE)
            .group_by(decision.outcome)
        ).all()
    )
    return DuplicateCounts(
        confirmed=decided.get("confirmed", 0),
        dismissed=decided.get("dismissed", 0),
        article=article,
        case=case,
        pending=article + case,
        late=late,
        reviewed_with_new_evidence=signals or 0,
    )
