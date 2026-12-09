"""Versioned DEV-only coverage disclosure for clinical approval."""

import hashlib
import hmac
import json

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agent.article_dedup import fingerprint
from agent.article_dedup import load_policy as article_policy
from agent.case_similarity import Catalog
from agent.case_similarity import load_policy as case_policy
from app.auth import MIN_SECRET_LENGTH
from app.config import Settings
from app.duplicate_rules import article_pending, case_pending, incident_case
from app.models import (
    ArticleDedupJob,
    CaseDedupJob,
    CaseDuplicateCandidate,
    CaseDuplicateEvidence,
    DuplicateCandidate,
    IndexingJob,
    Product,
)

RULE = "synthetic-approval-a-v1"
TOKEN_CONTEXT = b"literature-monitoring/clinical-approval/coverage/v2"


def synthetic_approval_enabled(settings: Settings) -> bool:
    """DEV approval, open to real cases too (ADR 0029): the setting and a usable secret."""
    return (
        settings.synthetic_clinical_approval_enabled
        and len(settings.jwt_secret.get_secret_value()) >= MIN_SECRET_LENGTH
    )


def describe_coverage(db: Session, case_id: int, article_id: int, settings: Settings) -> dict:
    article = article_policy()
    try:
        policy = case_policy()
    except (OSError, ValueError):
        policy = None
    comparison = db.get(CaseDedupJob, case_id)
    comparison_coverage = (comparison.coverage or {}) if comparison else {}
    comparison_catalog = comparison_coverage.get("catalog_version")
    if not isinstance(comparison_catalog, str) or not comparison_catalog.strip():
        comparison_catalog = None
    covered_input = comparison_coverage.get("origin_input_revision")
    article_job = db.get(ArticleDedupJob, article_id)
    policy_hash = fingerprint(policy.model_dump()) if policy else None
    article_policy_hash = fingerprint(article.model_dump()) if article else None
    index = db.scalar(select(IndexingJob).where(IndexingJob.case_id == case_id))
    pending_cases = db.execute(
        select(CaseDuplicateCandidate.id, CaseDuplicateEvidence.id)
        .outerjoin(
            CaseDuplicateEvidence, CaseDuplicateEvidence.candidate_id == CaseDuplicateCandidate.id
        )
        .where(incident_case(case_id), case_pending())
        .order_by(CaseDuplicateCandidate.id, CaseDuplicateEvidence.id)
    ).all()
    pending_articles = db.execute(
        select(DuplicateCandidate.id, DuplicateCandidate.evidence)
        .where(
            article_pending(),
            or_(
                DuplicateCandidate.article_low_id == article_id,
                DuplicateCandidate.article_high_id == article_id,
            ),
        )
        .order_by(DuplicateCandidate.id)
    ).all()
    catalog = Catalog(
        db.execute(select(Product.active_ingredient, Product.brand_names, Product.synonyms))
    )
    reasons = ["not_clinically_validated"]
    if pending_cases:
        reasons.append("pending_case_candidates")
    if pending_articles:
        reasons.append("pending_article_candidates")
    if not settings.indexing_enabled:
        reasons.append("indexing_disabled")
    elif index is None or index.completed_at is None:
        reasons.append("indexing_pending")
    if article is None:
        reasons.append("article_policy_not_configured")
    elif not article.active:
        reasons.append("article_policy_inactive")
    if policy is None:
        reasons.append("case_policy_not_configured")
    elif not policy.active:
        reasons.append("case_policy_inactive")
    if comparison is None or comparison.completed_at is None:
        reasons.append("comparison_pending")
    elif comparison.outcome != "completed":
        reasons.append(f"comparison_{comparison.outcome}")
    else:
        if (
            not covered_input
            or covered_input != comparison.input_revision
            or not comparison.revision
            or index is None
            or comparison.revision != (index.vector_profile or {}).get("revision")
        ):
            reasons.append("comparison_input_obsolete")
        if policy_hash is None or comparison.policy_hash != policy_hash:
            reasons.append("comparison_policy_obsolete")
        if comparison_catalog is None:
            reasons.append("comparison_catalog_unknown")
        elif comparison_catalog != catalog.version:
            reasons.append("comparison_catalog_obsolete")
    if article_job is None or article_job.completed_at is None:
        reasons.append("article_comparison_pending")
    elif article_job.outcome != "completed":
        reasons.append(f"article_comparison_{article_job.outcome}")
    elif article_job.policy_hash != article_policy_hash:
        reasons.append("article_comparison_policy_obsolete")
    return {
        "rule": RULE,
        "reasons": reasons,
        "case_policy": policy.version if policy else None,
        "article_policy": article.version if article else None,
        "case_policy_hash": policy_hash,
        "article_policy_hash": article_policy_hash,
        "case_outcome": comparison.outcome if comparison else None,
        "article_outcome": article_job.outcome if article_job else None,
        "vector_revision": (index.vector_profile or {}).get("revision") if index else None,
        "comparison_revision": comparison.revision if comparison else None,
        "comparison_input_revision": comparison.input_revision if comparison else None,
        "comparison_covered_input_revision": covered_input,
        "comparison_policy_hash": comparison.policy_hash if comparison else None,
        "article_comparison_policy_hash": article_job.policy_hash if article_job else None,
        "catalog_version": catalog.version,
        "comparison_catalog_version": comparison_catalog,
        "pending_case_count": len({row[0] for row in pending_cases}),
        "pending_article_count": len(pending_articles),
        "pending_evidence_fingerprint": fingerprint(
            [[list(row) for row in pending_cases], [list(row) for row in pending_articles]]
        ),
    }


def coverage_token(
    settings: Settings, case_id: int, role: str, approval: dict, coverage: dict
) -> str:
    payload = json.dumps([case_id, role, approval, coverage], sort_keys=True, separators=(",", ":"))
    key = hmac.digest(settings.jwt_secret.get_secret_value().encode(), TOKEN_CONTEXT, "sha256")
    return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()
