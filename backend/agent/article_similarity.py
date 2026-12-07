"""Claim durable article comparisons and read compatible T20 vectors."""

import hashlib
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from itertools import batched

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from agent.article_dedup import Policy, audit, exact_checks, fingerprint, save_candidate
from agent.indexing import MAX_ATTEMPTS as INDEX_ATTEMPTS
from app.models import Article, ArticleDedupJob, IndexingJob
from app.qdrant_client import QdrantClient, QdrantError

BATCH_SIZE = 128
MAX_ATTEMPTS = 3
LEASE = timedelta(minutes=10)
RETRY_DELAY = timedelta(minutes=1)


def composition(left: dict, right: dict) -> str:
    count = sum(profile["composition"] == "title_abstract" for profile in (left, right))
    return ("title_both", "mixed", "title_abstract_both")[count]


def verified_profile(profile: dict | None) -> bool:
    return bool(
        isinstance(profile, dict)
        and profile.get("version") == "article-index-v1"
        and profile.get("space") != "unspecified"
        and profile.get("composition") in ("title", "title_abstract")
        and type(profile.get("dimensions")) is int
        and profile["dimensions"] > 0
        and all(
            isinstance(profile.get(key), str) and profile[key]
            for key in ("space", "model", "preprocessing", "revision", "input_hash")
        )
    )


def space(profile: dict) -> tuple:
    return tuple(profile.get(key) for key in ("space", "model", "dimensions", "preprocessing"))


def compare_vectors(
    qdrant: QdrantClient,
    policy: Policy,
    article_id: int,
    profile: dict,
    targets: dict[int, dict],
) -> tuple[dict[int, dict], set[str]]:
    matches, anomalies = {}, set()

    def eligible_targets():
        for key, other in targets.items():
            if space(other) != space(profile):
                anomalies.add("vector_profile_incompatible")
                continue
            mode = composition(profile, other)
            threshold = getattr(policy.thresholds, mode)
            if threshold is None:
                anomalies.add("mode_policy_inactive")
                continue
            yield key, (mode, threshold)

    eligible_iterator = eligible_targets()
    try:
        if profile["dimensions"] != qdrant.dimensions:
            raise QdrantError("vector_profile_incompatible")
        with qdrant.article_reader() as reader:
            vector = reader.article_vector(article_id, profile["revision"])
            for items in batched(eligible_iterator, BATCH_SIZE):
                eligible = dict(items)
                batch = {key: targets[key]["revision"] for key in eligible}
                scores, problems = reader.article_scores(article_id, vector, batch)
                anomalies.update(problems)
                for key, score in scores.items():
                    mode, threshold = eligible[key]
                    if score >= threshold:
                        side_profiles = [
                            value
                            for _, value in sorted(((article_id, profile), (key, targets[key])))
                        ]
                        matches[key] = {
                            "version": policy.version,
                            "score": score,
                            "threshold": threshold,
                            "composition": mode,
                            "profiles": side_profiles,
                            "reason": (
                                "The cosine similarity meets the threshold for this composition."
                            ),
                        }
    except QdrantError as error:
        anomalies.add(str(error))
        # Finish classifying the snapshot without issuing more Qdrant requests.
        for _ in eligible_iterator:
            pass
    return matches, anomalies


def process_comparison(
    session: Callable[[], AbstractContextManager[Session]],
    qdrant: QdrantClient,
    policy: Policy | None,
) -> bool:
    if policy is None or not policy.active:
        return False
    policy_hash = fingerprint(policy.model_dump())
    started = time.monotonic()
    now = datetime.now(UTC)
    lease = now + LEASE
    with session() as db:
        item = db.execute(
            select(ArticleDedupJob, IndexingJob)
            .join(IndexingJob, IndexingJob.article_id == ArticleDedupJob.article_id)
            .where(
                or_(
                    ArticleDedupJob.completed_at.is_(None),
                    and_(
                        ArticleDedupJob.deferred_modes,
                        ArticleDedupJob.policy_hash.is_distinct_from(policy_hash),
                    ),
                ),
                ArticleDedupJob.available_at <= now,
                or_(IndexingJob.completed_at.is_not(None), IndexingJob.attempts >= INDEX_ATTEMPTS),
            )
            .order_by(ArticleDedupJob.available_at, ArticleDedupJob.article_id)
            .limit(1)
            .with_for_update(of=ArticleDedupJob, skip_locked=True)
        ).one_or_none()
        if item is None:
            return False
        job, indexed = item
        article_id, run_id, profile = job.article_id, job.search_run_id, indexed.vector_profile
        if not indexed.completed_at and indexed.available_at > now:
            job.available_at = indexed.available_at
            db.commit()
            return True
        previously_deferred = job.policy_hash == policy_hash and job.deferred_modes
        if job.policy_hash != policy_hash:
            job.attempts = 0
            job.policy_hash = policy_hash
        job.completed_at = None
        if (
            indexed.completed_at is None
            or not verified_profile(profile)
            or job.attempts >= MAX_ATTEMPTS
        ):
            if indexed.completed_at is None or job.attempts >= MAX_ATTEMPTS:
                outcome = "attempts_exhausted"
            else:
                outcome = "vector_profile_unverified"
            job.outcome, job.completed_at = outcome, now
            audit(db, article_id, run_id, "semantic", outcome, version=policy.version)
            db.commit()
            return True
        job.attempts += 1
        job.available_at = lease
        job.outcome = "attempt_reserved"
        db.commit()

    # Start the snapshot after claiming an already committed index. If two index commits
    # overlap, the comparison for the later commit can always see the earlier one.
    input_hash = hashlib.sha256(fingerprint(profile).encode())
    with session() as db:
        rows = db.execute(
            select(Article.id, IndexingJob.completed_at, IndexingJob.vector_profile)
            .outerjoin(IndexingJob, IndexingJob.article_id == Article.id)
            .where(Article.id != article_id)
            .order_by(Article.id)
            .execution_options(yield_per=BATCH_SIZE)
        )
        targets, anomalies = {}, set()
        for key, completed, other_profile in rows:
            if completed is None:
                anomalies.add("indexing_pending")
            elif not verified_profile(other_profile):
                anomalies.add("vector_profile_unverified")
            else:
                targets[key] = other_profile
                input_hash.update(fingerprint([key, other_profile]).encode())
    matches, problems = compare_vectors(qdrant, policy, article_id, profile, targets)
    anomalies.update(problems)

    with session() as db:
        job = db.scalar(
            select(ArticleDedupJob)
            .where(ArticleDedupJob.article_id == article_id, ArticleDedupJob.available_at == lease)
            .with_for_update()
        )
        if job is None:
            return True
        origin = db.get_one(Article, article_id)
        for ids in batched(sorted(matches), BATCH_SIZE):
            matched_articles = {
                article.id: article
                for article in db.scalars(select(Article).where(Article.id.in_(ids)))
            }
            for key in ids:
                evidence = matches[key]
                other = matched_articles.get(key)
                if other is None:
                    anomalies.add("article_missing")
                    continue
                evidence["exact_checks"] = exact_checks(origin, other)
                identity = fingerprint({name: evidence[name] for name in ("profiles", "threshold")})
                save_candidate(
                    db,
                    article_id,
                    key,
                    run_id,
                    {f"semantic:{policy.version}:{identity}": evidence},
                )
        retry = any(
            problem
            in {
                "qdrant_unavailable",
                "point_missing",
                "point_revision_mismatch",
                "qdrant_http_408",
                "qdrant_http_429",
            }
            or problem.startswith(("qdrant_http_5", "qdrant_invalid", "qdrant_unexpected"))
            for problem in anomalies
        )
        terminal_error = any(
            problem.startswith("qdrant_http_4")
            and problem not in {"qdrant_http_408", "qdrant_http_429"}
            for problem in anomalies
        )
        if retry and not terminal_error and job.attempts < MAX_ATTEMPTS:
            outcome = (
                "qdrant_unavailable" if "qdrant_unavailable" in anomalies else "partial_coverage"
            )
            job.available_at = datetime.now(UTC) + RETRY_DELAY
        else:
            if terminal_error:
                outcome = "permanent_error"
            elif retry:
                outcome = "attempts_exhausted"
            elif anomalies:
                outcome = "partial_coverage"
            else:
                outcome = "completed_with_matches" if matches else "completed_without_matches"
            job.completed_at = datetime.now(UTC)
            job.available_at = job.completed_at
        job.outcome = outcome
        job.deferred_modes = previously_deferred or "mode_policy_inactive" in anomalies
        audit(
            db,
            article_id,
            run_id,
            "semantic",
            outcome,
            version=policy.version,
            policy_hash=policy_hash,
            input_hash=input_hash.hexdigest(),
            matches=len(matches),
            diagnostics=sorted(anomalies),
            indexed_profiles=len(targets),
            attempts=job.attempts,
            model=profile["model"],
            duration_ms=int((time.monotonic() - started) * 1000),
        )
        db.commit()
    return True
