"""Functional rules shared by duplicate review, clinical lists and the graph."""

from sqlalchemy import and_, func, or_, select
from sqlalchemy import case as sql_case
from sqlalchemy.orm import aliased

from app.models import (
    AuditEvent,
    Case,
    CaseDuplicateCandidate,
    DuplicateCandidate,
    DuplicateDecision,
    SearchRun,
)

RULE_VERSION = "duplicate-review-v1"
CLINICAL_RULE_VERSION = "duplicate-review-v2"
REVIEW_CYCLE = 1
OPEN_CASE_STATES = ("to_be_reviewed", "in_progress")
EXCLUDED_STATES = ("excluded_duplicate", "excluded_rejected")


def undecided(candidate, decision_column):  # noqa: ANN001, ANN201
    return (
        ~select(DuplicateDecision.id)
        .where(decision_column == candidate.id, DuplicateDecision.cycle == REVIEW_CYCLE)
        .correlate(candidate)
        .exists()
    )


def article_pending():  # noqa: ANN201
    return undecided(DuplicateCandidate, DuplicateDecision.article_candidate_id)


def case_pending(candidate=CaseDuplicateCandidate):  # noqa: ANN001, ANN201
    endpoint = aliased(Case)
    unavailable = (
        select(endpoint.id)
        .where(
            endpoint.id.in_((candidate.case_low_id, candidate.case_high_id)),
            endpoint.status.in_(EXCLUDED_STATES),
        )
        .correlate(candidate)
        .exists()
    )
    return and_(undecided(candidate, DuplicateDecision.case_candidate_id), ~unavailable)


def _creation_run(endpoint):  # noqa: ANN001, ANN201
    return (
        select(func.min(AuditEvent.search_run_id))
        .where(
            AuditEvent.case_id == endpoint.id,
            AuditEvent.action == "case.created",
            AuditEvent.actor_type == "agent",
        )
        .having(func.count() == 1)
        .correlate(endpoint)
        .scalar_subquery()
    )


def _responsibility():  # noqa: ANN202
    candidate = aliased(CaseDuplicateCandidate)
    low, high = aliased(Case), aliased(Case)
    low_run, high_run = aliased(SearchRun), aliased(SearchRun)
    low_historical = func.coalesce(low_run.finished_at <= high_run.started_at, False)
    high_historical = func.coalesce(high_run.finished_at <= low_run.started_at, False)
    same_run = low_run.id == high_run.id
    # Require asymmetric, disjoint run intervals. Missing or conflicting provenance blocks both.
    low_historical, high_historical = (
        and_(low_run.id != high_run.id, low_historical, ~high_historical),
        and_(low_run.id != high_run.id, high_historical, ~low_historical),
    )
    low_open = low.status.in_(OPEN_CASE_STATES)
    high_open = high.status.in_(OPEN_CASE_STATES)
    pending = case_pending(candidate)
    low_blocked = and_(
        pending,
        low_open,
        or_(high.status == "approved", and_(high_open, ~func.coalesce(low_historical, False))),
    )
    high_blocked = and_(
        pending,
        high_open,
        or_(low.status == "approved", and_(low_open, ~func.coalesce(high_historical, False))),
    )
    reason = sql_case(
        (~pending, "not_pending"),
        (and_(low.status == "approved", high.status == "approved"), "both_approved"),
        (or_(low.status == "approved", high.status == "approved"), "approved_reference"),
        (same_run, "same_creation_run"),
        (or_(low_historical, high_historical), "historical_reference"),
        else_="ambiguous_creation_provenance",
    )
    query = (
        select(
            candidate.id.label("pair_id"),
            low.id.label("low_id"),
            high.id.label("high_id"),
            low_run.id.label("low_creation_run_id"),
            high_run.id.label("high_creation_run_id"),
            low_blocked.label("low_blocked"),
            high_blocked.label("high_blocked"),
            reason.label("reason"),
        )
        .select_from(candidate)
        .join(low, low.id == candidate.case_low_id)
        .join(high, high.id == candidate.case_high_id)
        .outerjoin(low_run, low_run.id == _creation_run(low))
        .outerjoin(high_run, high_run.id == _creation_run(high))
    )
    return query, candidate, low_blocked, high_blocked


def pair_responsibility(db, candidate_id: int):  # noqa: ANN001, ANN201
    query, candidate, _, _ = _responsibility()
    return db.execute(query.where(candidate.id == candidate_id)).one()


def clinical_blocked(case=Case):  # noqa: ANN001, ANN201
    """Block cases with at least one incident pair assigning them responsibility."""
    query, candidate, low_blocked, high_blocked = _responsibility()
    return (
        query.with_only_columns(candidate.id)
        .where(
            or_(
                and_(case.id == candidate.case_low_id, low_blocked),
                and_(case.id == candidate.case_high_id, high_blocked),
            )
        )
        .correlate(case)
        .exists()
    )


def clinical_visible(case=Case):  # noqa: ANN001, ANN201
    return and_(case.status != "excluded_duplicate", ~clinical_blocked(case))


def incident_case(case_id: int):  # noqa: ANN201
    return or_(
        CaseDuplicateCandidate.case_low_id == case_id,
        CaseDuplicateCandidate.case_high_id == case_id,
    )


def exclusion_options(db, endpoints: list[Case]) -> list[int]:  # noqa: ANN001
    if any(item.status in EXCLUDED_STATES for item in endpoints):
        return []
    retained = set(
        db.scalars(
            select(DuplicateDecision.retained_case_id).where(
                DuplicateDecision.retained_case_id.in_([item.id for item in endpoints])
            )
        )
    )
    return [
        item.id for item in endpoints if item.status in OPEN_CASE_STATES and item.id not in retained
    ]
