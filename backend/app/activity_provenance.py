"""Relations derived from authorized references, independent of event chronology."""

from typing import Literal

from pydantic import BaseModel
from sqlalchemy import BigInteger, case, cast, func, literal, select, union
from sqlalchemy.orm import Session
from sqlalchemy.sql.selectable import Subquery

from app.audit import Action
from app.duplicate_rules import clinical_visible
from app.models import Article, AuditEvent, Case


class RunRelation(BaseModel):
    kind: Literal["execution", "work_context", "resource_origin", "related_resource", "unknown"]
    run_id: int | None
    evidence: Literal["event_run", "case_created", "article_origin"]
    reliability: Literal["recorded", "ambiguous"]


def event_relations(events: Subquery):
    """Resolve authorized references before a run filter or page boundary is applied."""
    e = events.c
    article_origin = (
        select(Article.search_run_id.label("run_id"))
        .where(Article.id == e.article_id)
        .correlate(events)
    )
    pair_articles = (
        select(Article.search_run_id.label("run_id"))
        .where(Article.id.in_((e["_article_low_id"], e["_article_high_id"])))
        .correlate(events)
    )

    def case_origins(kind: str, *case_ids):
        certain = (func.count(func.distinct(AuditEvent.search_run_id)) == 1) & (
            func.count(AuditEvent.search_run_id) == func.count()
        )
        return (
            select(
                case(
                    (certain, func.min(AuditEvent.search_run_id)), else_=cast(None, BigInteger)
                ).label("run_id"),
                case((certain, kind), else_="unknown").label("kind"),
                literal("case_created").label("evidence"),
            )
            .where(AuditEvent.case_id.in_(case_ids), AuditEvent.action == Action.CASE_CREATED)
            .group_by(AuditEvent.case_id)
            .correlate(events)
        )

    def tag(query, kind: str, evidence: str):
        return query.add_columns(literal(kind).label("kind"), literal(evidence).label("evidence"))

    return union(
        tag(select(e.execution_run_id.label("run_id")).correlate(events), "execution", "event_run"),
        tag(
            select(e.work_context_run_id.label("run_id")).correlate(events),
            "work_context",
            "event_run",
        ),
        tag(article_origin, "resource_origin", "article_origin"),
        case_origins("related_resource", e.case_id),
        tag(pair_articles, "related_resource", "article_origin"),
        case_origins("related_resource", e["_case_low_id"], e["_case_high_id"]),
    ).lateral("activity_relations")


def resource_origins(
    db: Session, *, case_ids: set[int], article_ids: set[int]
) -> dict[tuple[str, int], RunRelation]:
    """Resolve origin only for IDs selected by the current authorization policy.

    An article origin is independent of case creation. Conflicting creation
    records leave the case origin ambiguous even when the article origin is known.
    """
    origins: dict[tuple[str, int], RunRelation] = {}
    if article_ids:
        rows = db.execute(
            select(Article.id, Article.search_run_id).where(
                Article.id.in_(article_ids), Article.search_run_id.is_not(None)
            )
        )
        for article_id, run_id in rows:
            origins["article", article_id] = RunRelation(
                kind="resource_origin",
                run_id=run_id,
                evidence="article_origin",
                reliability="recorded",
            )
    if case_ids:
        candidates: dict[int, set[int | None]] = {}
        rows = db.execute(
            select(AuditEvent.case_id, AuditEvent.search_run_id)
            .join(Case, Case.id == AuditEvent.case_id)
            .where(
                AuditEvent.action == Action.CASE_CREATED, Case.id.in_(case_ids), clinical_visible()
            )
            .distinct()
        )
        for case_id, run_id in rows:
            candidates.setdefault(case_id, set()).add(run_id)
        for case_id, run_ids in candidates.items():
            if len(run_ids) == 1 and None not in run_ids:
                origins["case", case_id] = RunRelation(
                    kind="resource_origin",
                    run_id=next(iter(run_ids)),
                    evidence="case_created",
                    reliability="recorded",
                )
            elif len(run_ids) > 1:
                origins["case", case_id] = RunRelation(
                    kind="unknown",
                    run_id=None,
                    evidence="case_created",
                    reliability="ambiguous",
                )
    return origins
