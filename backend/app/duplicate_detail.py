"""Read a pair and build the versioned manifest used for human decisions."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from agent.article_dedup import RULES, exact_checks, fingerprint
from agent.article_dedup import load_policy as article_policy
from agent.case_similarity import load_policy as case_policy
from app.case_detail import CaseInfo, FieldInfo, load_detail, safe_url
from app.config import Settings
from app.duplicate_queries import Level, article_detected_at, detected_late
from app.duplicate_rules import (
    CLINICAL_RULE_VERSION,
    EXCLUDED_STATES,
    REVIEW_CYCLE,
    exclusion_options,
    pair_responsibility,
)
from app.models import (
    Article,
    ArticleDedupJob,
    AuditEvent,
    Case,
    CaseDedupJob,
    CaseDuplicateCandidate,
    CaseDuplicateEvidence,
    CaseDuplicateExplanation,
    DuplicateCandidate,
    DuplicateDecision,
    IndexingJob,
    SearchRun,
    Source,
)

Candidate = DuplicateCandidate | CaseDuplicateCandidate
ReviewState = Literal["pending", "confirmed", "dismissed", "unavailable"]


class Explanation(BaseModel):
    id: int
    prompt_version: str
    status: Literal["available", "pending", "disabled", "failed"]
    text: str | None
    completed_at: datetime | None


class Evidence(BaseModel):
    id: str
    method: Literal["article_exact", "article_semantic", "case_weighted"]
    recorded_at: datetime | None
    origin_id: int
    search_run_id: int | None
    details: dict[str, Any]
    compatibility: Literal["unknown", "changed", "verified_for_inputs"] = "unknown"
    compatibility_scope: str | None = None
    explanations: list[Explanation] = []


class Endpoint(BaseModel):
    id: int
    article_id: int
    title: str
    authors: list[str]
    doi: str | None
    year: int | None
    source: str
    url: str | None
    case: CaseInfo | None = None
    fields: list[FieldInfo] = []


class WorkStatus(BaseModel):
    record_id: int
    status: Literal[
        "disabled", "waiting_for_index", "pending", "partial", "failed", "completed", "unknown"
    ]
    diagnostic: str | None = None


class ReviewResponsibility(BaseModel):
    blocked_case_ids: list[int]
    reason: Literal[
        "not_pending",
        "both_approved",
        "approved_reference",
        "same_creation_run",
        "historical_reference",
        "ambiguous_creation_provenance",
    ]
    rule_version: str
    left_creation_run_id: int | None
    right_creation_run_id: int | None


class PairDetail(BaseModel):
    level: Level
    id: int
    origin_id: int
    search_run_id: int | None
    detected_at: datetime | None
    late: bool
    left: Endpoint
    right: Endpoint
    state: ReviewState
    cycle: int
    review_version: str
    has_new_evidence: bool
    evidence: list[Evidence]
    comparison: list[WorkStatus]
    responsibility: ReviewResponsibility | None
    can_dismiss: bool
    can_confirm: bool
    exclusion_options: list[int]
    related_candidate_ids: list[int]
    related_other_level_ids: list[int]
    # Same figure as the list: see PairRow.similarity.
    similarity: float | None = None


def _similarity(pair: Candidate, evidence: list[Evidence]) -> float | None:
    if isinstance(pair, CaseDuplicateCandidate) and pair.field_similarity is not None:
        return pair.field_similarity
    method = "case_weighted" if isinstance(pair, CaseDuplicateCandidate) else "article_semantic"
    for item in evidence:
        score = item.details.get("score")
        if item.method == method and isinstance(score, int | float):
            return float(score)
    return None


def candidate_model(level: Level):  # noqa: ANN201
    return DuplicateCandidate if level == "article" else CaseDuplicateCandidate


def endpoints(pair: Candidate) -> tuple[int, int]:
    if isinstance(pair, DuplicateCandidate):
        return pair.article_low_id, pair.article_high_id
    return pair.case_low_id, pair.case_high_id


def decision_query(level: Level, candidate_id: int):  # noqa: ANN201
    column = (
        DuplicateDecision.article_candidate_id
        if level == "article"
        else DuplicateDecision.case_candidate_id
    )
    return (
        select(DuplicateDecision)
        .where(column == candidate_id)
        .order_by(
            DuplicateDecision.cycle.desc(),
        )
    )


def endpoint(db: Session, item_id: int, level: Level) -> Endpoint:
    if level == "case":
        detail = load_detail(db, item_id)
        assert detail is not None
        article = detail.article
        return Endpoint(
            id=item_id,
            article_id=article.id,
            title=article.title,
            authors=article.authors,
            doi=article.doi,
            year=article.year,
            source=article.source_name,
            url=article.url,
            case=detail.case,
            fields=detail.fields,
        )
    article = db.get_one(Article, item_id)
    return Endpoint(
        id=item_id,
        article_id=item_id,
        title=article.title,
        authors=article.authors or [],
        doi=article.doi,
        year=article.publication_year,
        url=safe_url(article.url),
        source=db.get_one(Source, article.source_id).name,
    )


def read_evidence(db: Session, pair: Candidate, settings: Settings) -> list[Evidence]:
    is_case = isinstance(pair, CaseDuplicateCandidate)
    column = IndexingJob.case_id if is_case else IndexingJob.article_id
    latest = [
        db.scalar(
            select(IndexingJob.vector_profile).where(
                column == item,
                IndexingJob.completed_at.is_not(None),
            )
        )
        for item in endpoints(pair)
    ]
    if isinstance(pair, DuplicateCandidate):
        left, right = (db.get_one(Article, item) for item in endpoints(pair))
        checks = exact_checks(left, right)
        legacy_dates = {}
        if any("recorded_at" not in item for item in pair.evidence.values()):
            events = db.scalars(
                select(AuditEvent)
                .where(
                    AuditEvent.action == "article.duplicate_detected",
                    AuditEvent.new_value["candidate_id"].astext == str(pair.id),
                )
                .order_by(AuditEvent.occurred_at)
            )
            for event in events:
                for key in event.new_value.get("evidence", {}):
                    legacy_dates.setdefault(key, event.occurred_at)
        return [
            Evidence(
                id=key,
                method="article_exact" if key.startswith("exact:") else "article_semantic",
                origin_id=data.get("origin_article_id", pair.origin_article_id),
                search_run_id=data.get("search_run_id", pair.search_run_id),
                recorded_at=data.get("recorded_at") or legacy_dates.get(key),
                details=data,
                compatibility=(
                    exact_compatibility(left, checks, key, data)
                    if key.startswith("exact:")
                    else profile_compatibility(latest, data.get("profiles"))
                ),
                compatibility_scope="Exact criterion"
                if key.startswith("exact:")
                else "Indexed profiles",
            )
            for key, data in sorted(pair.evidence.items())
        ]

    rows = list(
        db.scalars(
            select(CaseDuplicateEvidence)
            .where(CaseDuplicateEvidence.candidate_id == pair.id)
            .order_by(CaseDuplicateEvidence.id.desc())
        )
    )
    explanations: dict[int, list[Explanation]] = {}
    for job in db.scalars(
        select(CaseDuplicateExplanation)
        .where(CaseDuplicateExplanation.evidence_id.in_([row.id for row in rows]))
        .order_by(CaseDuplicateExplanation.id)
    ):
        status = "pending"
        if job.outcome == "succeeded":
            status = "available"
        elif job.completed_at is not None:
            status = "failed"
        elif not settings.case_explanation_enabled or not settings.azure_openai_llm_deployment:
            status = "disabled"
        explanations.setdefault(job.evidence_id, []).append(
            Explanation(
                id=job.id,
                prompt_version=job.prompt_version,
                status=status,
                text=job.explanation,
                completed_at=job.completed_at,
            )
        )
    statuses = {str(item): db.get_one(Case, item).status for item in endpoints(pair)}
    return [
        Evidence(
            id=str(row.id),
            method="case_weighted",
            origin_id=row.origin_case_id,
            search_run_id=row.search_run_id,
            recorded_at=row.created_at,
            details=row.details,
            compatibility=case_input_compatibility(row.details, latest, statuses),
            compatibility_scope=(
                "Only indexed profiles and recorded clinical statuses were checked. "
                "Structured inputs, their provenance, catalog and scoring policy were not verified."
            ),
            explanations=explanations.get(row.id, []),
        )
        for row in rows
    ]


def case_input_compatibility(details: dict, current_profiles: list, statuses: dict) -> str:
    observed = details.get("case_statuses")
    if isinstance(observed, dict) and any(
        key in observed and observed[key] != status for key, status in statuses.items()
    ):
        return "changed"
    if profile_compatibility(current_profiles, details.get("profiles")) == "changed":
        return "changed"
    # Equal embeddings and statuses cannot establish equivalence of scoring inputs.
    return "unknown"


def exact_compatibility(left: Article, checks: dict, key: str, data: dict) -> str:
    criterion = data.get("criterion")
    if criterion not in checks or data.get("version") != RULES:
        return "unknown"
    if checks[criterion] != "match" or key.rsplit(":", 1)[-1] != fingerprint(
        getattr(left, f"{criterion}_key")
    ):
        return "changed"
    return "verified_for_inputs"


def profile_compatibility(current: list, original: object) -> str:
    if (
        not isinstance(original, list)
        or len(original) != 2
        or not all(original)
        or not all(current)
    ):
        return "unknown"
    return "verified_for_inputs" if original == current else "changed"


def comparison_status(db: Session, pair: Candidate, settings: Settings) -> list[WorkStatus]:
    article_level = isinstance(pair, DuplicateCandidate)
    model = ArticleDedupJob if article_level else CaseDedupJob
    article_config = article_policy() if article_level else None
    disabled = not settings.indexing_enabled or (
        (article_config is None or not article_config.active)
        if article_level
        else not case_policy().active
    )
    result = []
    for item in endpoints(pair):
        job = db.get(model, item)
        outcome = job.outcome if job else None
        if disabled or outcome in {
            "embeddings_disabled",
            "policy_inactive",
            "policy_not_configured",
        }:
            status = "disabled"
        elif outcome in {"indexing_pending", "deferred"}:
            status = "waiting_for_index"
        elif outcome in {"partial", "partial_coverage"}:
            status = "partial"
        elif outcome in {
            "failed",
            "permanent_error",
            "attempts_exhausted",
            "vector_profile_unverified",
        }:
            status = "failed"
        elif outcome and outcome.startswith("completed"):
            status = "completed"
        else:
            status = "pending" if job else "unknown"
        result.append(WorkStatus(record_id=item, status=status, diagnostic=outcome))
    return result


def view(db: Session, level: Level, pair: Candidate) -> PairDetail:
    settings = Settings()
    left, right = (endpoint(db, item, level) for item in endpoints(pair))
    evidence = read_evidence(db, pair, settings)
    current = db.scalar(decision_query(level, pair.id).limit(1))
    state: ReviewState = current.outcome if current else "pending"
    options = []
    responsibility = None
    if isinstance(pair, CaseDuplicateCandidate):
        assigned = pair_responsibility(db, pair.id)
        responsibility = ReviewResponsibility(
            blocked_case_ids=[
                item_id
                for item_id, blocked in (
                    (assigned.low_id, assigned.low_blocked),
                    (assigned.high_id, assigned.high_blocked),
                )
                if blocked
            ],
            reason=assigned.reason,
            rule_version=CLINICAL_RULE_VERSION,
            left_creation_run_id=assigned.low_creation_run_id,
            right_creation_run_id=assigned.high_creation_run_id,
        )
        cases = [db.get_one(Case, item) for item in endpoints(pair)]
        if state == "pending" and any(case.status in EXCLUDED_STATES for case in cases):
            state = "unavailable"
        if state == "pending":
            options = exclusion_options(db, cases)
        origin_id, detected_at = pair.origin_case_id, pair.created_at
        low, high = CaseDuplicateCandidate.case_low_id, CaseDuplicateCandidate.case_high_id
    else:
        origin_id = pair.origin_article_id
        detected_at = db.scalar(
            select(article_detected_at()).where(DuplicateCandidate.id == pair.id)
        )
        low, high = DuplicateCandidate.article_low_id, DuplicateCandidate.article_high_id
    model = candidate_model(level)
    related = list(
        db.scalars(
            select(model.id)
            .where(
                model.id != pair.id,
                low.in_(endpoints(pair)) | high.in_(endpoints(pair)),
            )
            .order_by(model.id)
            .limit(25)
        )
    )
    if isinstance(pair, CaseDuplicateCandidate):
        article_ids = {left.article_id, right.article_id}
        other_model = DuplicateCandidate
        other_match = other_model.article_low_id.in_(article_ids) | other_model.article_high_id.in_(
            article_ids
        )
    else:
        case_ids = select(Case.id).where(Case.article_id.in_(endpoints(pair)))
        other_model = CaseDuplicateCandidate
        other_match = other_model.case_low_id.in_(case_ids) | other_model.case_high_id.in_(case_ids)
    related_other = list(
        db.scalars(select(other_model.id).where(other_match).order_by(other_model.id).limit(25))
    )
    late = False
    if pair.search_run_id is not None and detected_at is not None:
        origin_article = db.get_one(Case, origin_id).article_id if left.case else origin_id
        late = bool(
            db.scalar(
                select(detected_late(detected_at, pair.search_run_id, origin_article))
                .select_from(SearchRun)
                .where(SearchRun.id == pair.search_run_id)
            )
        )
    ids = sorted(item.id for item in evidence)
    version = fingerprint(
        [
            level,
            pair.id,
            REVIEW_CYCLE,
            [item.model_dump(mode="json") for item in (left, right)],
            ids,
            [item.model_dump(mode="json") for item in evidence] if level == "article" else None,
            state,
            options,
            *([responsibility.model_dump(mode="json")] if responsibility else []),
        ]
    )
    return PairDetail(
        similarity=_similarity(pair, evidence),
        level=level,
        id=pair.id,
        origin_id=origin_id,
        search_run_id=pair.search_run_id,
        detected_at=detected_at,
        late=late,
        left=left,
        right=right,
        state=state,
        cycle=REVIEW_CYCLE,
        review_version=version,
        has_new_evidence=bool(current and set(ids) - set(current.manifest["evidence_ids"])),
        evidence=evidence,
        related_candidate_ids=related,
        related_other_level_ids=related_other,
        comparison=comparison_status(db, pair, settings),
        responsibility=responsibility,
        can_dismiss=state == "pending",
        can_confirm=state == "pending" and (level == "article" or bool(options)),
        exclusion_options=options,
    )
