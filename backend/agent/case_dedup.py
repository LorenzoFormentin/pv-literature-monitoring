"""Compare verified case points and persist evidence before requesting an explanation."""

import hashlib
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import batched, islice
from uuid import uuid4

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import and_, any_, func, or_, select, update
from sqlalchemy import case as sql_case
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from agent.article_dedup import fingerprint
from agent.case_schema import load_fields
from agent.case_similarity import (
    PARAMETERS,
    Catalog,
    FieldSimilarity,
    Policy,
    compare,
    field_similarities,
    input_identity,
)
from agent.indexing import (
    LEASE,
    MAX_ATTEMPTS,
    RETRY_DELAY,
    case_document_values,
    case_preprocessing,
)
from app.audit import Action, Event, record_event
from app.field_values import correction_state, effective_value
from app.indexing_jobs import enqueue_case_comparison
from app.models import (
    Case,
    CaseDedupJob,
    CaseDuplicateCandidate,
    CaseDuplicateEvidence,
    CaseDuplicateExplanation,
    CaseField,
    CaseSchema,
    IndexingJob,
    Product,
)
from app.notification_work import enqueue as enqueue_notification
from app.qdrant_client import QdrantClient, QdrantError

ELIGIBLE = ("to_be_reviewed", "in_progress", "approved")
BATCH_SIZE = 128
NETWORK_BUDGET_SECONDS = 120
# Pin the released prompt without reading it on the detection path.
EXPLANATION_PROMPT_VERSION = "case_duplicate_explanation@v1#aff073f3"
PROFILE_SPACE = ("space", "model", "dimensions")


@dataclass
class CaseSnapshot:
    case_id: int
    article_id: int
    status: str
    run_id: int | None
    profile: dict | None
    index_state: str
    values: dict = field(default_factory=dict)
    references: dict = field(default_factory=dict)
    input_revision: str | None = None

    def verify(self, dimensions: int) -> str | None:
        if self.index_state != "indexed":
            return self.index_state
        profile = self.profile if isinstance(self.profile, dict) else {}
        if (
            profile.get("version") != "case-index-v1"
            or profile.get("space") == "unspecified"
            or not all(
                isinstance(profile.get(key), str) and profile[key]
                for key in ("space", "model", "revision", "input_hash")
            )
            or type(profile.get("dimensions")) is not int
        ):
            return "vector_profile_unverified"
        if profile.get("preprocessing") not in ("case-document-v1", "case-document-v2"):
            return "vector_profile_unverified"
        if profile["preprocessing"] != case_preprocessing(self.values.get("active_substance")):
            return "case_input_changed"
        if profile["dimensions"] != dimensions:
            return "vector_profile_incompatible"
        description, _ = case_document_values(
            self.case_id, self.article_id, self.status, self.values
        )
        if (
            not description
            or profile["input_hash"] != hashlib.sha256(description.encode()).hexdigest()
        ):
            return "case_input_changed"
        return None


def snapshot(db: Session, origin_id: int) -> tuple[dict[int, CaseSnapshot], Catalog]:
    catalog = Catalog(
        db.execute(select(Product.active_ingredient, Product.brand_names, Product.synonyms))
    )
    selected_passage = sql_case(
        (CaseField.correction_state == "set", CaseField.operator_passage),
        else_=CaseField.passage,
    )
    passage_array = sql_case((func.jsonb_typeof(selected_passage) == "array", selected_passage))
    passages = func.jsonb_array_elements(passage_array).column_valued("block")
    references = (
        select(func.jsonb_agg(passages.op("-")("text")))
        .where(func.jsonb_typeof(passages) == "object")
        .correlate(CaseField)
        .scalar_subquery()
    )
    fields = (
        select(
            CaseField.case_id,
            CaseField.operator_value,
            CaseField.ai_value,
            CaseField.correction_state,
            references.label("passage"),
            CaseSchema.field_key,
        )
        .join(CaseSchema, CaseSchema.id == CaseField.field_id)
        .where(CaseSchema.field_key.in_(PARAMETERS[:-1]))
        .subquery()
    )
    rows = db.execute(
        select(
            Case.id,
            Case.article_id,
            Case.status,
            IndexingJob.search_run_id,
            IndexingJob.completed_at,
            IndexingJob.attempts,
            IndexingJob.available_at,
            IndexingJob.vector_profile,
            CaseDedupJob.input_revision,
            fields.c.field_key,
            fields.c.operator_value,
            fields.c.ai_value,
            fields.c.correction_state,
            fields.c.passage,
        )
        .outerjoin(IndexingJob, IndexingJob.case_id == Case.id)
        .outerjoin(CaseDedupJob, CaseDedupJob.case_id == Case.id)
        .outerjoin(fields, fields.c.case_id == Case.id)
        .where(or_(Case.id == origin_id, Case.status.in_(ELIGIBLE)))
        .order_by(Case.id)
        .execution_options(yield_per=BATCH_SIZE)
    )
    now = datetime.now(UTC)
    cases = {}
    for (
        case_id,
        article,
        status,
        run,
        complete,
        attempts,
        available,
        profile,
        input_revision,
        key,
        edited,
        ai,
        correction,
        passage,
    ) in rows:
        if case_id not in cases:
            if complete is not None:
                state = "indexed"
            elif attempts is None:
                state = "index_job_missing"
            elif attempts >= MAX_ATTEMPTS and available <= now:
                state = "index_attempts_exhausted"
            else:
                state = "index_pending"
            cases[case_id] = CaseSnapshot(
                case_id, article, status, run, profile, state, input_revision=input_revision
            )
        if key is not None:
            current = cases[case_id]
            state = correction_state(correction, edited)
            current.values[key] = effective_value(correction, edited, ai)
            current.references[key] = {
                "source": "ai" if state == "inherit" else "operator",
                "passages": [
                    {"block_index": block.get("block_index"), "locations": block.get("locations")}
                    for block in (passage or [])
                    if isinstance(block, dict)
                ]
                if state == "inherit" or correction == "set"
                else [],
            }
    return cases, catalog


def audit(db, action, case_id, article_id, run_id, details, *, agent_details=None):
    manual = action in (Action.CASE_DEDUP_REQUEUED, Action.CASE_EXPLANATION_REQUEUED)
    return record_event(
        db,
        Event(
            actor_type="agent" if run_id is not None and not manual else "system",
            action=action,
            case_id=case_id,
            article_id=article_id,
            search_run_id=run_id,
            new_value=details,
            agent_details=agent_details,
        ),
    )


def persist(db, origin, peer, run_id, details, policy_hash, catalog_version, similarity=None):
    low, high = sorted((origin, peer), key=lambda case: case.case_id)
    identity = fingerprint(
        [
            policy_hash,
            catalog_version,
            [case.profile["revision"] for case in (low, high)],
            details["input_fingerprints"],
        ]
    )
    inserted = db.scalar(
        insert(CaseDuplicateCandidate)
        .values(
            case_low_id=low.case_id,
            case_high_id=high.case_id,
            origin_case_id=origin.case_id,
            search_run_id=run_id,
            # T32: written once, with the pair; a pair that exists keeps its first value.
            **dict(
                zip(
                    ("field_similarity", "fields_compared", "fields_total"),
                    similarity or (None, None, None),
                    strict=True,
                )
            ),
        )
        .on_conflict_do_nothing(constraint="uq_duplicate_cases")
        .returning(CaseDuplicateCandidate.id)
    )
    candidate_id = (
        inserted
        if inserted is not None
        else db.scalar(
            select(CaseDuplicateCandidate.id).where(
                CaseDuplicateCandidate.case_low_id == low.case_id,
                CaseDuplicateCandidate.case_high_id == high.case_id,
            )
        )
    )
    evidence_id = db.scalar(
        insert(CaseDuplicateEvidence)
        .values(
            candidate_id=candidate_id,
            fingerprint=identity,
            origin_case_id=origin.case_id,
            search_run_id=run_id,
            details=details,
        )
        .on_conflict_do_nothing(constraint="uq_case_duplicate_evidence")
        .returning(CaseDuplicateEvidence.id)
    )
    if evidence_id is not None:
        db.add(
            CaseDuplicateExplanation(
                evidence_id=evidence_id, prompt_version=EXPLANATION_PROMPT_VERSION
            )
        )
        event = audit(
            db,
            Action.CASE_DUPLICATE_DETECTED,
            origin.case_id,
            origin.article_id,
            run_id,
            {
                "candidate_id": candidate_id,
                "evidence_id": evidence_id,
                "peer_case_id": peer.case_id,
                "policy_hash": policy_hash,
                "new_candidate": inserted is not None,
            },
        )
        if inserted is not None:
            enqueue_notification(
                db, "case_duplicate", candidate_id, audit_event_id=event.id, evidence_id=evidence_id
            )
            enqueue_notification(db, "reconcile_case", low.case_id)
            enqueue_notification(db, "reconcile_case", high.case_id)


def claim(db, policy_hash, now):
    peer = aliased(IndexingJob)
    # Exhaustion alone does not provide a vector. Wake only on confirmed indexing.
    # Consume observed completions when granting fresh attempts, so a crash after
    # the claim cannot repeatedly reopen the job for the same completion.
    ready_peers = (
        select(peer.case_id)
        .where(
            peer.case_id == any_(CaseDedupJob.pending_case_ids),
            peer.completed_at.is_not(None),
        )
        .correlate(CaseDedupJob)
    )
    peer_ready = ready_peers.exists()
    row = db.execute(
        select(CaseDedupJob, IndexingJob, peer_ready)
        .outerjoin(IndexingJob, IndexingJob.case_id == CaseDedupJob.case_id)
        .where(
            CaseDedupJob.available_at <= now,
            or_(
                CaseDedupJob.completed_at.is_(None),
                peer_ready,
                and_(
                    CaseDedupJob.outcome != "completed",
                    CaseDedupJob.policy_hash.is_distinct_from(policy_hash),
                ),
            ),
            or_(
                IndexingJob.id.is_(None),
                IndexingJob.completed_at.is_not(None),
                and_(IndexingJob.attempts >= MAX_ATTEMPTS, IndexingJob.available_at <= now),
            ),
        )
        .order_by(CaseDedupJob.available_at, CaseDedupJob.case_id)
        .limit(1)
        .with_for_update(of=CaseDedupJob, skip_locked=True)
    ).one_or_none()
    if row is None:
        return None
    job, index, peer_ready = row
    if job.completed_at is not None and peer_ready:
        ready = set(
            db.scalars(
                select(IndexingJob.case_id).where(
                    IndexingJob.case_id.in_(job.pending_case_ids),
                    IndexingJob.completed_at.is_not(None),
                )
            )
        )
        if ready:
            job.pending_case_ids = [
                case_id for case_id in job.pending_case_ids if case_id not in ready
            ]
            job.attempts = 0
    if job.policy_hash != policy_hash:
        job.attempts = 0
    job.policy_hash = policy_hash
    if job.attempts >= MAX_ATTEMPTS:
        case = db.get_one(Case, job.case_id)
        job.completed_at = now
        job.lease = None
        job.outcome = "partial" if (job.coverage or {}).get("evaluated") else "failed"
        job.coverage = {**(job.coverage or {}), "attempts_exhausted": True}
        audit(
            db,
            Action.CASE_DEDUP_CHECKED,
            case.id,
            case.article_id,
            job.search_run_id,
            {
                "outcome": job.outcome,
                "attempts_exhausted": True,
                "policy_hash": policy_hash,
            },
        )
        return ()
    job.attempts += 1
    job.available_at = now + LEASE
    job.completed_at = None
    job.lease = uuid4().hex
    job.outcome = "reserved"
    return (
        job.case_id,
        job.search_run_id,
        job.lease,
        job.revision,
        (job.coverage or {}).get("continuation"),
        (index.vector_profile if index is not None and index.completed_at else None),
    )


def compare_cases(
    cases,
    origin,
    catalog,
    qdrant,
    policy,
    expected_space=None,
    continuation=None,
    record_pending=None,
):
    resolved = {
        key: catalog.resolve(case.values.get("active_substance")) for key, case in cases.items()
    }
    source = resolved[origin.case_id]
    reasons = Counter()
    coverage = dict(
        included=0,
        excluded=0,
        evaluated=0,
        insufficient=0,
        unscorable=0,
        below_threshold=0,
        matches=0,
        retrieval=policy.retrieval,
    )
    targets = {}
    pending = []
    population = {"included": [], "excluded": []}
    source_reason = origin.verify(qdrant.dimensions)
    if not source_reason and expected_space and origin.profile["space"] != expected_space:
        source_reason = "vector_profile_incompatible"
    if source_reason:
        reasons[source_reason] += 1
    for key, peer in cases.items():
        if key == origin.case_id:
            continue
        substance = resolved[key]
        if (
            policy.retrieval == "primary"
            and source.state == substance.state == "resolved"
            and not source.keys & substance.keys
        ):
            coverage["excluded"] += 1
            population["excluded"].append(key)
            continue
        coverage["included"] += 1
        population["included"].append(key)
        reason = peer.verify(qdrant.dimensions)
        if reason:
            reasons[reason] += 1
            if reason == "index_pending":
                pending.append(key)
        elif not source_reason and any(
            origin.profile[name] != peer.profile[name] for name in PROFILE_SPACE
        ):
            reasons["vector_profile_incompatible"] += 1
        elif not source_reason:
            targets[key] = peer.profile["revision"]

    if pending and record_pending is not None:
        record_pending(pending)
    # The cursor covers only a contiguous, verified prefix of this exact population.
    # Stream individual case digests to avoid another archive-sized JSON allocation.
    snapshot_hash = hashlib.sha256(
        fingerprint([policy.model_dump(), catalog.version, expected_space]).encode()
    )
    for key, case in cases.items():
        snapshot_hash.update(
            fingerprint(
                [
                    key,
                    case.status,
                    case.index_state,
                    case.profile,
                    case.input_revision,
                    case.values,
                    case.references,
                ]
            ).encode()
        )
    identity = snapshot_hash.hexdigest()
    prefix_fields = ("evaluated", "insufficient", "below_threshold", "unscorable", "matches")
    offset = 0
    prefix = dict.fromkeys(prefix_fields, 0)
    if continuation and continuation["snapshot"] == identity:
        offset = continuation["offset"]
        prefix = continuation["counts"].copy()
        coverage.update(prefix)
    saved_offset = offset
    prefix_open = True
    matches = {}
    started = time.monotonic()
    if targets:
        try:
            with qdrant.reader("cases") as reader:
                vector = reader.vector(origin.case_id, origin.profile["revision"])
                for ids in batched(islice(targets, offset, None), BATCH_SIZE):
                    if time.monotonic() - started > NETWORK_BUDGET_SECONDS:
                        reasons["comparison_time_budget"] += 1
                        break
                    scores, anomalies = reader.scores(
                        origin.case_id, vector, {key: targets[key] for key in ids}
                    )
                    reasons.update(anomalies)
                    prefix_open = prefix_open and not anomalies
                    for key, cosine in scores.items():
                        low, high = sorted((origin.case_id, key))
                        details = compare(
                            policy,
                            cases[low].values,
                            cases[high].values,
                            (resolved[low], resolved[high]),
                            cosine,
                        )
                        coverage["evaluated"] += 1
                        if details["score"] is None:
                            coverage["unscorable"] += 1
                        elif not details["sufficient"]:
                            coverage["insufficient"] += 1
                        elif not details["matched"]:
                            coverage["below_threshold"] += 1
                        if details["matched"]:
                            coverage["matches"] += 1
                            matches[key] = {
                                **details,
                                "policy": policy.model_dump(),
                                "catalog_version": catalog.version,
                                "input_fingerprints": [
                                    fingerprint(
                                        input_identity(
                                            policy,
                                            cases[k].values,
                                            resolved[k],
                                            cases[k].references,
                                        )
                                    )
                                    for k in (low, high)
                                ],
                                "profiles": [cases[low].profile, cases[high].profile],
                                "inputs": [
                                    {
                                        "case_id": case.case_id,
                                        "article_id": case.article_id,
                                        "search_run_id": case.run_id,
                                    }
                                    for case in (cases[low], cases[high])
                                ],
                                "references": [cases[low].references, cases[high].references],
                            }
                    if prefix_open:
                        offset += len(ids)
                        prefix = {name: coverage[name] for name in prefix_fields}
        except QdrantError as error:
            reasons[str(error)] += 1
        except SoftTimeLimitExceeded:
            reasons["comparison_time_budget"] += 1
    # Population and all pending-index causes were classified before the first Qdrant read.
    coverage.update(
        diagnostics=dict(reasons),
        catalog_version=catalog.version,
        source_substance_state=source.state,
        population_fingerprints={
            category: fingerprint(ids) for category, ids in population.items()
        },
        unevaluated=coverage["included"] - coverage["evaluated"],
    )
    if offset and offset < len(targets):
        coverage["continuation"] = {"snapshot": identity, "offset": offset, "counts": prefix}
    progress = (
        offset > saved_offset
        and "comparison_time_budget" in reasons
        and (not continuation or continuation["snapshot"] == identity)
    )
    return matches, coverage, pending, progress


def new_pair_similarities(
    session, origin_id: int, peer_ids, embeddings
) -> dict[int, FieldSimilarity]:
    """Field similarity (T32, ADR 0032) of the pairs this comparison would create. Read in a short
    session, computed before the write transaction: no lock is held during the network call.
    Pairs that already exist are left out: their value is never recomputed."""
    if not peer_ids or embeddings is None:
        return {}
    ids = sorted({origin_id, *peer_ids})
    with session() as db:
        existing = set(
            db.execute(
                select(
                    CaseDuplicateCandidate.case_low_id, CaseDuplicateCandidate.case_high_id
                ).where(
                    CaseDuplicateCandidate.case_low_id.in_(ids),
                    CaseDuplicateCandidate.case_high_id.in_(ids),
                )
            ).all()
        )
        new = [peer for peer in peer_ids if tuple(sorted((origin_id, peer))) not in existing]
        if not new:
            return {}
        try:
            fields = load_fields(db)
        except ValueError:
            return {peer: (None, None, 0) for peer in new}
        values: dict[int, dict] = {case_id: {} for case_id in ids}
        for case_id, key, state, operator, ai in db.execute(
            select(
                CaseField.case_id,
                CaseSchema.field_key,
                CaseField.correction_state,
                CaseField.operator_value,
                CaseField.ai_value,
            )
            .join(CaseSchema, CaseSchema.id == CaseField.field_id)
            .where(CaseField.case_id.in_(ids), CaseSchema.field_key.in_(fields.keys))
        ):
            values[case_id][key] = effective_value(state, operator, ai)
    return field_similarities(
        {peer: (values[origin_id], values[peer]) for peer in new}, fields.keys, embeddings
    )


def process_comparison(
    session,
    qdrant: QdrantClient,
    policy: Policy,
    expected_space: str | None = None,
    embeddings=None,
) -> bool:
    if not policy.active:
        return False
    policy_hash = fingerprint(policy.model_dump())
    started = time.monotonic()
    with session() as db:
        work = claim(db, policy_hash, datetime.now(UTC))
        db.commit()
    if not work:
        return work is not None
    case_id, run_id, lease, revision, continuation, claimed_profile = work
    snapshot_started_at = datetime.now(UTC)
    with session() as db:
        cases, catalog = snapshot(db, case_id)
    origin = cases[case_id]

    def record_pending(pending):
        # Record dependencies before remote I/O so a hard interruption retains them.
        with session() as db:
            db.execute(
                update(CaseDedupJob)
                .where(
                    CaseDedupJob.case_id == case_id,
                    CaseDedupJob.lease == lease,
                    CaseDedupJob.available_at > func.clock_timestamp(),
                )
                .values(pending_case_ids=pending)
            )
            db.commit()

    if origin.status in ELIGIBLE:
        matches, coverage, pending, progress = compare_cases(
            cases, origin, catalog, qdrant, policy, expected_space, continuation, record_pending
        )
    else:
        matches, pending, progress = {}, [], False
        coverage = dict(
            included=0,
            excluded=0,
            evaluated=0,
            insufficient=0,
            below_threshold=0,
            unscorable=0,
            matches=0,
            unevaluated=0,
            diagnostics={},
            origin_ineligible=True,
        )
    similarities = new_pair_similarities(session, case_id, sorted(matches), embeddings)
    now = datetime.now(UTC)
    with session() as db:
        # Acquire case rows before the job, following the review and clinical write order.
        # The snapshot remains historical if fields changed during the vector search.
        if matches:
            db.execute(
                select(Case.id)
                .where(Case.id.in_({case_id, *matches}))
                .order_by(Case.id)
                .with_for_update(key_share=True)
            ).all()
        job = db.scalar(
            select(CaseDedupJob)
            .where(
                CaseDedupJob.case_id == case_id,
                CaseDedupJob.lease == lease,
                CaseDedupJob.available_at > func.clock_timestamp(),
            )
            .with_for_update()
        )
        if job is None or job.available_at <= datetime.now(UTC):
            return True
        expires_at = job.available_at
        current_profile = db.scalar(
            select(IndexingJob.vector_profile).where(
                IndexingJob.case_id == case_id, IndexingJob.completed_at.is_not(None)
            )
        )
        if (
            claimed_profile != current_profile
            or origin.profile != current_profile
            or job.revision != revision
            or job.input_revision != origin.input_revision
        ):
            job.lease = None
            job.available_at = now
            job.outcome = "deferred"
            job.attempts -= 1
            db.commit()
            return True
        for key in sorted(matches):
            persist(
                db,
                origin,
                cases[key],
                run_id,
                {
                    **matches[key],
                    "policy_hash": policy_hash,
                    "snapshot_started_at": snapshot_started_at.isoformat(),
                    "case_statuses": {
                        str(item.case_id): item.status for item in (origin, cases[key])
                    },
                },
                policy_hash,
                catalog.version,
                similarities.get(key),
            )
        diagnostics = coverage["diagnostics"]
        revisions = {
            peer_id: current
            for peer_id, current in db.execute(
                select(Case.id, CaseDedupJob.input_revision)
                .outerjoin(CaseDedupJob, CaseDedupJob.case_id == Case.id)
                .where(Case.status.in_(ELIGIBLE))
            )
        }
        changed_peers = sum(
            peer_id != case_id
            and (peer_id not in revisions or peer.input_revision != revisions[peer_id])
            for peer_id, peer in cases.items()
        )
        if changed_peers:
            diagnostics["peer_input_obsolete"] = changed_peers
            coverage.pop("continuation", None)
        permanent = any(
            code.startswith("qdrant_http_4") and code not in {"qdrant_http_408", "qdrant_http_429"}
            for code in diagnostics
        )
        transient = any(
            code
            in {
                "point_missing",
                "point_revision_mismatch",
                "qdrant_unavailable",
                "qdrant_http_408",
                "qdrant_http_429",
                "comparison_time_budget",
            }
            or code.startswith(("qdrant_http_5", "qdrant_invalid", "qdrant_unexpected"))
            for code in diagnostics
        )
        if progress and set(diagnostics) <= {
            "comparison_time_budget",
            "index_pending",
            "index_job_missing",
            "vector_profile_unverified",
            "vector_profile_incompatible",
            "index_attempts_exhausted",
            "case_input_changed",
        }:
            # Successful slices do not consume the failure budget.
            job.attempts = 0
        retry = transient and not permanent and job.attempts < MAX_ATTEMPTS
        outcome = "completed"
        if diagnostics:
            if coverage["evaluated"] > 0 or diagnostics.keys() <= {
                "index_job_missing",
                "vector_profile_unverified",
                "vector_profile_incompatible",
                "index_attempts_exhausted",
                "case_input_changed",
                "peer_input_obsolete",
            }:
                outcome = "partial"
            elif retry or "index_pending" in diagnostics and not (permanent or transient):
                outcome = "deferred"
            else:
                outcome = "failed"
        # Keep prior diagnostic causes even if a later retry is interrupted earlier.
        history = set((job.coverage or {}).get("observed_diagnostics", []))
        coverage.update(
            origin_input_revision=origin.input_revision,
            observed_diagnostics=sorted(history | diagnostics.keys()),
            attempts_exhausted=transient and not permanent and not retry,
            matches_in_attempt=len(matches),
        )
        job.coverage = coverage
        # A known pending peer can change coverage even if it commits between snapshot
        # and finalization. Poll its committed state, rather than relying on a wakeup.
        job.pending_case_ids = pending
        job.outcome = outcome
        job.lease = None
        job.completed_at = None if retry else now
        job.available_at = now + RETRY_DELAY if retry else now
        audit(
            db,
            Action.CASE_DEDUP_CHECKED,
            case_id,
            origin.article_id,
            run_id,
            {
                **{key: value for key, value in coverage.items() if key != "continuation"},
                "policy_hash": policy_hash,
                "outcome": outcome,
                "duration_ms": int((time.monotonic() - started) * 1000),
            },
        )
        if db.scalar(select(func.clock_timestamp())) >= expires_at:
            db.rollback()
            return True
        db.commit()
    return True


def requeue_comparison(db: Session, case_id: int) -> None:
    case = db.get(Case, case_id)
    if case is None:
        raise ValueError("An existing case is required")
    index = db.scalar(select(IndexingJob).where(IndexingJob.case_id == case_id))
    enqueue_case_comparison(db, case_id, index.search_run_id if index else None)
    job = db.scalar(select(CaseDedupJob).where(CaseDedupJob.case_id == case_id).with_for_update())
    now = datetime.now(UTC)
    if job.lease is not None and job.available_at > now:
        raise ValueError("The case comparison is reserved; requeue after the lease expires")
    job.attempts = 0
    job.pending_case_ids = []
    job.available_at = now
    job.completed_at = None
    job.lease = None
    job.outcome = "deferred"
    audit(
        db,
        Action.CASE_DEDUP_REQUEUED,
        case_id,
        case.article_id,
        job.search_run_id,
        {"case_id": case_id},
    )
