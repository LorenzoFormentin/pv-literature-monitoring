"""Current operational observations, separate from the recorded run closure."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import case, func, literal, or_, select, union_all
from sqlalchemy.orm import Session
from sqlalchemy.sql.selectable import Subquery

from app.duplicate_rules import clinical_visible
from app.models import (
    ArticleDedupJob,
    Case,
    CaseDedupJob,
    CaseDuplicateCandidate,
    DuplicateObligation,
    DuplicatePause,
    IndexingJob,
)


class SourceObservation(BaseModel):
    source_id: int
    consultation_count: int
    failed_consultations: int
    partial_consultations: int
    last_consultation_at: datetime | None
    state: Literal["recorded", "unrecorded"]


class WorkObservation(BaseModel):
    family: Literal[
        "indexing",
        "article_dedup",
        "case_dedup",
        "duplicate_review",
        "clinical_review",
        "duplicate_obligations",
        "clinical_obligations",
    ]
    active: int
    ended: int


def sources_observed(
    db: Session, events: Subquery, run_id: int, selected: list[int]
) -> list[SourceObservation]:
    e = events.c
    consultations = {
        row.source_id: row
        for row in db.execute(
            select(
                e.source_id,
                func.count().label("consultation_count"),
                func.count().filter(e.result == "failed").label("failed_consultations"),
                func.count().filter(e.result == "partial").label("partial_consultations"),
                func.max(e.occurred_at).label("last_consultation_at"),
            )
            .where(e.category == "source", e.execution_run_id == run_id, e.source_id.is_not(None))
            .group_by(e.source_id)
        )
    }
    return [
        SourceObservation(
            source_id=source_id,
            consultation_count=0,
            failed_consultations=0,
            partial_consultations=0,
            last_consultation_at=None,
            state="unrecorded",
        )
        if source_id not in consultations
        else SourceObservation(**consultations[source_id]._mapping, state="recorded")
        for source_id in sorted(set(selected) | consultations.keys())
    ]


def work_observed(db: Session, run_id: int) -> list[WorkObservation]:
    index = IndexingJob
    comparison = CaseDedupJob
    pause = DuplicatePause
    obligation = DuplicateObligation
    pair = CaseDuplicateCandidate
    visible_case_obligation = (
        select(Case.id).where(Case.id == obligation.clinical_case_id, clinical_visible()).exists()
    )
    hidden_pair_endpoint = (
        select(Case.id)
        .where(Case.id.in_((pair.case_low_id, pair.case_high_id)), ~clinical_visible())
        .correlate(pair)
        .exists()
    )
    visible_case_pair = (
        select(pair.id)
        .where(pair.id == obligation.case_candidate_id, ~hidden_pair_endpoint)
        .exists()
    )
    visible_obligation = or_(
        obligation.article_candidate_id.is_not(None), visible_case_obligation, visible_case_pair
    )
    jobs = union_all(
        select(index.completed_at, literal("indexing").label("family")).where(
            index.search_run_id == run_id,
            or_(
                index.case_id.is_(None),
                select(Case.id).where(Case.id == index.case_id, clinical_visible()).exists(),
            ),
        ),
        select(ArticleDedupJob.completed_at, literal("article_dedup")).where(
            ArticleDedupJob.search_run_id == run_id
        ),
        select(comparison.completed_at, literal("case_dedup"))
        .join(Case, Case.id == comparison.case_id)
        .where(comparison.search_run_id == run_id, clinical_visible()),
        select(
            pause.completed_at,
            case((pause.kind == "clinical", "clinical_review"), else_="duplicate_review"),
        ).where(
            pause.search_run_id == run_id,
            pause.kind.in_(("duplicate", "clinical")),
            select(obligation.id)
            .where(obligation.pause_id == pause.id, visible_obligation)
            .exists(),
        ),
        select(
            case((obligation.resolution.is_not(None), pause.created_at)),
            case((pause.kind == "clinical", "clinical_obligations"), else_="duplicate_obligations"),
        )
        .select_from(obligation)
        .join(pause, pause.id == obligation.pause_id)
        .where(
            pause.search_run_id == run_id,
            pause.kind.in_(("duplicate", "clinical")),
            visible_obligation,
        ),
    ).subquery()
    rows = db.execute(
        select(
            jobs.c.family,
            func.count().filter(jobs.c.completed_at.is_(None)).label("active"),
            func.count().filter(jobs.c.completed_at.is_not(None)).label("ended"),
        )
        .group_by(jobs.c.family)
        .order_by(jobs.c.family)
    ).mappings()
    return [WorkObservation.model_validate(row) for row in rows]
