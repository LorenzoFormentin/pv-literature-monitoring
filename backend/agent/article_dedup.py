"""Article matching and transactionally audited candidate enrichment."""

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.audit import AgentDetails, Event, record_event
from app.models import Article, ArticleDedupJob, DuplicateCandidate, IndexingJob
from app.notification_work import enqueue as enqueue_notification

RULES = "article-keys-v1"
EXACT_KEYS = ("doi", "sha256", "title")
EXTRACTED_STATUSES = (
    "text_extracted",
    "selected",
    "discarded",
    "screened_in",
    "screened_out",
    "screening_failed",
    "cases_created",
    "no_case_found",
    "extraction_failed",
)
MATCH_REASONS = {
    "doi": "The canonical DOIs match.",
    "sha256": "The SHA-256 digests of the original files match.",
    "title": "The normalized titles match.",
}


class Thresholds(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title_abstract_both: float | None = Field(ge=-1, le=1)
    mixed: float | None = Field(ge=-1, le=1)
    title_both: float | None = Field(ge=-1, le=1)


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str
    thresholds: Thresholds

    @property
    def active(self) -> bool:
        return any(threshold is not None for threshold in self.thresholds.model_dump().values())


def load_policy() -> Policy | None:
    try:
        return Policy.model_validate_json(
            Path(__file__).with_name("article_dedup_v1.json").read_bytes()
        )
    except (OSError, ValueError):
        return None


def fingerprint(data: object) -> str:
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def audit(
    db: Session, article_id: int, run_id: int | None, phase: str, outcome: str, **details: Any
) -> None:
    record_event(
        db,
        Event(
            actor_type="agent" if run_id is not None else "system",
            action="article.dedup_checked",
            article_id=article_id,
            search_run_id=run_id,
            new_value={"phase": phase, **details},
            agent_details=AgentDetails(
                outcome=outcome,
                duration_ms=details.get("duration_ms"),
                input_hash=details.get("input_hash"),
                model=details.get("model"),
                output_hash=fingerprint(details),
            ),
        ),
    )


def save_candidate(
    db: Session, article_id: int, target_id: int, run_id: int | None, evidence: dict
) -> bool:
    low, high = sorted((article_id, target_id))
    if low == high or not evidence:
        return False
    created = db.scalar(
        insert(DuplicateCandidate)
        .values(
            article_low_id=low,
            article_high_id=high,
            origin_article_id=article_id,
            search_run_id=run_id,
            evidence={},
            created_at=func.clock_timestamp(),
        )
        .on_conflict_do_nothing(constraint="uq_duplicate_articles")
        .returning(DuplicateCandidate.id)
    )
    candidate = db.scalars(
        select(DuplicateCandidate)
        .where(
            DuplicateCandidate.article_low_id == low,
            DuplicateCandidate.article_high_id == high,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()
    new = {key: value for key, value in evidence.items() if key not in candidate.evidence}
    if not new:
        return False
    candidate.evidence = {
        **candidate.evidence,
        **{
            key: {
                **value,
                "origin_article_id": article_id,
                "search_run_id": run_id,
                "recorded_at": datetime.now(UTC).isoformat(),
            }
            for key, value in new.items()
        },
    }
    event = record_event(
        db,
        Event(
            actor_type="agent" if run_id is not None else "system",
            action="article.duplicate_detected",
            article_id=article_id,
            search_run_id=run_id,
            new_value={
                "candidate_id": candidate.id,
                "other_article_id": target_id,
                "change": "new_pair" if created is not None else "new_evidence",
                "evidence": new,
            },
        ),
    )
    if created is not None:
        enqueue_notification(db, "article_duplicate", candidate.id, audit_event_id=event.id)
    return True


def exact_checks(source: Article, other: Article) -> dict[str, str]:
    checks = {}
    for key in EXACT_KEYS:
        value, candidate = getattr(source, f"{key}_key"), getattr(other, f"{key}_key")
        if key == "sha256":
            value = value if source.status in EXTRACTED_STATUSES else None
            candidate = candidate if other.status in EXTRACTED_STATUSES else None
        checks[key] = (
            "unavailable"
            if value is None or candidate is None
            else "match"
            if value == candidate
            else "different"
        )
    return checks


def check_article(db: Session, article_id: int, run_id: int, indexing_enabled: bool) -> None:
    started = time.monotonic()
    article = db.get_one(Article, article_id)
    filters = []
    for key in EXACT_KEYS:
        value = getattr(article, f"{key}_key")
        if value is None:
            continue
        column = getattr(Article, f"{key}_key")
        equal = column == value
        # The B-tree indexes fixed-size hashes. The full value still guards against collisions.
        if key == "sha256":
            filters.append(equal & Article.status.in_(EXTRACTED_STATUSES))
        else:
            filters.append(equal & (func.md5(column) == func.md5(value)))
    candidates = (
        list(
            db.scalars(
                select(Article).where(Article.id != article_id, or_(*filters)).order_by(Article.id)
            )
        )
        if filters
        else []
    )
    for other in candidates:
        checks = exact_checks(article, other)
        evidence = {
            f"exact:{RULES}:{key}:{fingerprint(getattr(article, f'{key}_key'))}": {
                "version": RULES,
                "criterion": key,
                "reason": MATCH_REASONS[key],
                "checks": checks,
            }
            for key, result in checks.items()
            if result == "match"
        }
        save_candidate(db, article_id, other.id, run_id, evidence)
    audit(
        db,
        article_id,
        run_id,
        "exact",
        "completed_with_matches" if candidates else "completed_without_matches",
        version=RULES,
        matches=len(candidates),
        unavailable=[key for key in EXACT_KEYS if getattr(article, f"{key}_key") is None],
        input_hash=fingerprint([getattr(article, f"{key}_key") for key in EXACT_KEYS]),
        duration_ms=int((time.monotonic() - started) * 1000),
    )
    policy = load_policy()
    if not indexing_enabled:
        outcome = "embeddings_disabled"
    elif policy is None:
        outcome = "policy_not_configured"
    elif not policy.active:
        outcome = "policy_inactive"
    else:
        index = db.scalar(select(IndexingJob).where(IndexingJob.article_id == article_id))
        outcome = "queued" if index and index.completed_at else "indexing_pending"
    queued = db.scalar(
        insert(ArticleDedupJob)
        .values(article_id=article_id, search_run_id=run_id, outcome=outcome)
        .on_conflict_do_nothing()
        .returning(ArticleDedupJob.article_id)
    )
    if queued is not None:
        audit(
            db,
            article_id,
            run_id,
            "semantic",
            outcome,
            version=policy.version if policy else None,
        )
    db.commit()


def requeue_comparison(db: Session, article_id: int) -> None:
    """Reset an existing comparison, or opt one historical article into comparison."""
    if db.get(Article, article_id) is None:
        raise ValueError("An existing article is required")
    stmt = insert(ArticleDedupJob).values(
        article_id=article_id,
        search_run_id=select(Article.search_run_id)
        .where(Article.id == article_id)
        .scalar_subquery(),
        outcome="queued",
    )
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=[ArticleDedupJob.article_id],
            set_={
                "attempts": 0,
                "available_at": datetime.now(UTC),
                "completed_at": None,
                "outcome": "queued",
                "policy_hash": None,
                "deferred_modes": False,
            },
        )
    )
    job = db.get_one(ArticleDedupJob, article_id)
    audit(db, article_id, job.search_run_id, "semantic", "requeued")
