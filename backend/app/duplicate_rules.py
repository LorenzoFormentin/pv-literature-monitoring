"""Functional rules shared by duplicate review, clinical lists and the graph."""

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import aliased

from app.models import Case, CaseDuplicateCandidate, DuplicateCandidate, DuplicateDecision

RULE_VERSION = "duplicate-review-v1"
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


def clinical_blocked(case=Case):  # noqa: ANN001, ANN201
    """Block the originating open case, or the open case paired with an approved origin."""
    candidate = aliased(CaseDuplicateCandidate)
    origin = aliased(Case)
    pending = (
        select(candidate.id)
        .join(origin, origin.id == candidate.origin_case_id)
        .where(
            or_(
                candidate.origin_case_id == case.id,
                and_(
                    origin.status == "approved",
                    case.id.in_((candidate.case_low_id, candidate.case_high_id)),
                ),
            ),
            case_pending(candidate),
        )
        .correlate(case)
        .exists()
    )
    return and_(case.status.in_(OPEN_CASE_STATES), pending)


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
