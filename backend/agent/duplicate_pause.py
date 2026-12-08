"""Persist fixed duplicate review obligations and reconcile them with LangGraph."""

from datetime import timedelta
from uuid import uuid4

from langgraph.types import Command
from sqlalchemy import func, literal, or_, select, union_all

from app.audit import Event, record_event
from app.duplicate_rules import EXCLUDED_STATES, REVIEW_CYCLE, article_pending, case_pending
from app.models import (
    Case,
    CaseDuplicateCandidate,
    DuplicateCandidate,
    DuplicateDecision,
    DuplicateObligation,
    DuplicatePause,
)

MAX_ATTEMPTS = 4
RETRY_DELAY = timedelta(seconds=30)
LEASE_TIME = timedelta(minutes=2)


def active_pause(article_id, kind: str | None = None):  # noqa: ANN001, ANN201
    query = select(DuplicatePause).where(
        DuplicatePause.article_id == article_id, DuplicatePause.completed_at.is_(None)
    )
    return query if kind is None else query.where(DuplicatePause.kind == kind)


def prepare_pause(session, article_id: int, run_id: int) -> int | None:  # noqa: ANN001
    with session() as db:
        if pause := db.scalar(active_pause(article_id, "duplicate")):
            return pause.id
        # A committed cutoff belongs to this run even if LangGraph had not yet
        # checkpointed the node's return value when the process stopped.
        if db.scalar(
            select(DuplicatePause.id)
            .where(
                DuplicatePause.article_id == article_id,
                DuplicatePause.search_run_id == run_id,
                DuplicatePause.kind == "duplicate",
                DuplicatePause.completed_at.is_not(None),
            )
            .limit(1)
        ):
            return None
        # A single statement gives article and case candidates the same MVCC cutoff.
        article = select(DuplicateCandidate.id, literal(1).label("level")).where(
            article_pending(),
            or_(
                DuplicateCandidate.article_low_id == article_id,
                DuplicateCandidate.article_high_id == article_id,
            ),
        )
        case_ids = select(Case.id).where(Case.article_id == article_id)
        candidate = CaseDuplicateCandidate
        case = select(candidate.id, literal(2).label("level")).where(
            case_pending(),
            or_(candidate.case_low_id.in_(case_ids), candidate.case_high_id.in_(case_ids)),
        )
        candidates = union_all(article, case, select(literal(None), literal(0))).subquery()
        rows = db.execute(select(candidates, func.statement_timestamp().label("cutoff"))).all()
        obligations = [row for row in rows if row.level]
        cutoff = rows[0].cutoff
        pause = DuplicatePause(
            article_id=article_id,
            search_run_id=run_id,
            state="preparing" if obligations else "clear",
            created_at=cutoff,
            completed_at=None if obligations else cutoff,
            available_at=cutoff if obligations else None,
        )
        db.add(pause)
        db.flush()
        db.add_all(
            DuplicateObligation(
                pause_id=pause.id,
                cycle=REVIEW_CYCLE,
                article_candidate_id=item.id if item.level == 1 else None,
                case_candidate_id=item.id if item.level == 2 else None,
            )
            for item in obligations
        )
        if obligations:
            audit(db, pause, "prepared")
        pause_id = pause.id if obligations else None
        db.commit()
        return pause_id


def prepare_clinical_pause(session, article_id: int, run_id: int) -> int | None:  # noqa: ANN001
    with session() as db:
        if pause := db.scalar(active_pause(article_id, "clinical")):
            return pause.id
        if db.scalar(
            select(DuplicatePause.id).where(
                DuplicatePause.article_id == article_id,
                DuplicatePause.search_run_id == run_id,
                DuplicatePause.kind == "clinical",
            )
        ):
            return None
        cases = db.execute(
            select(Case.id, Case.status).where(Case.article_id == article_id).order_by(Case.id)
        ).all()
        if not cases or all(status in (*EXCLUDED_STATES, "approved") for _, status in cases):
            return None
        now = db.scalar(select(func.clock_timestamp()))
        pause = DuplicatePause(
            article_id=article_id,
            search_run_id=run_id,
            kind="clinical",
            state="preparing",
            available_at=now,
        )
        db.add(pause)
        db.flush()
        db.add_all(
            DuplicateObligation(pause_id=pause.id, clinical_case_id=case_id, cycle=1)
            for case_id, _ in cases
        )
        audit(db, pause, "prepared")
        pause_id = pause.id
        db.commit()
        return pause_id


def audit(db, pause: DuplicatePause, outcome: str, **details) -> None:  # noqa: ANN001, ANN003
    record_event(
        db,
        Event(
            actor_type="system",
            action="duplicate.pause_updated",
            entity_id=str(pause.id),
            search_run_id=pause.search_run_id,
            new_value={
                "outcome": outcome,
                "article_id": pause.article_id,
                "kind": pause.kind,
                **details,
            },
        ),
    )


def resolve_obligations(db, pause: DuplicatePause) -> bool:  # noqa: ANN001
    complete = True
    for obligation in db.scalars(
        select(DuplicateObligation)
        .where(
            DuplicateObligation.pause_id == pause.id,
            DuplicateObligation.resolution.is_(None),
        )
        .order_by(DuplicateObligation.id)
    ):
        if obligation.clinical_case_id is not None:
            case = db.get_one(Case, obligation.clinical_case_id)
            if case.status in (*EXCLUDED_STATES, "approved"):
                obligation.resolution = case.status
                audit(
                    db,
                    pause,
                    "clinical_obligation_resolved",
                    case_id=case.id,
                    resolution=case.status,
                    obligation_id=obligation.id,
                )
            else:
                complete = False
            continue
        if obligation.case_candidate_id is not None:
            column = DuplicateDecision.case_candidate_id
            candidate_id = obligation.case_candidate_id
        else:
            column = DuplicateDecision.article_candidate_id
            candidate_id = obligation.article_candidate_id
        decision = db.scalar(
            select(DuplicateDecision.id).where(
                column == candidate_id,
                DuplicateDecision.cycle == obligation.cycle,
            )
        )
        if decision is not None:
            obligation.resolution = "decided"
            continue
        if obligation.case_candidate_id is not None:
            pair = db.get_one(CaseDuplicateCandidate, candidate_id)
            terminal = db.scalar(
                select(Case.id)
                .where(
                    Case.id.in_((pair.case_low_id, pair.case_high_id)),
                    Case.status.in_(EXCLUDED_STATES),
                )
                .limit(1)
            )
            if terminal is not None:
                obligation.resolution = "endpoint_excluded"
                audit(
                    db,
                    pause,
                    "obligation_inapplicable",
                    obligation_id=obligation.id,
                    case_id=terminal,
                )
                continue
        complete = False
    return complete


def claim_pause(session):  # noqa: ANN001, ANN201
    with session() as db:
        now = db.scalar(select(func.clock_timestamp()))
        pause = db.scalar(
            select(DuplicatePause)
            .where(
                DuplicatePause.completed_at.is_(None),
                DuplicatePause.available_at <= now,
            )
            .order_by(DuplicatePause.available_at, DuplicatePause.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if pause is None:
            return None
        # Waiting for a human is not an execution attempt.
        if pause.state == "waiting" and not resolve_obligations(db, pause):
            pause.available_at = None
            db.commit()
            return None
        if pause.attempts >= MAX_ATTEMPTS:
            pause.state, pause.diagnostic, pause.available_at = "failed", "attempts_exhausted", None
            pause.lease = None
            audit(db, pause, "failed", diagnostic=pause.diagnostic)
            db.commit()
            return None
        pause.attempts += 1
        pause.lease = uuid4().hex
        pause.available_at = now + LEASE_TIME
        claim = pause.id, pause.article_id, pause.search_run_id, pause.lease
        db.commit()
        return claim


def checkpoint_action(pause: DuplicatePause, snapshot) -> str:  # noqa: ANN001
    if (
        snapshot.values.get("article_id") != pause.article_id
        or snapshot.values.get("search_run_id") != pause.search_run_id
    ):
        return "incompatible"
    clinical = pause.kind == "clinical"
    key = "clinical_pause_id" if clinical else "duplicate_pause_id"
    prepared = "prepare_clinical_review" if clinical else "prepare_duplicate_review"
    review = "review_approval" if clinical else "review_duplicates"
    if snapshot.values.get(f"resumed_{key}") == pause.id:
        if not clinical and snapshot.values.get("review_flow_version") == 2:
            if "prepare_clinical_review" in snapshot.next and not snapshot.interrupts:
                return "continue"
            return "finalize"
        return "incompatible" if snapshot.next or snapshot.interrupts else "finalize"
    config = (snapshot.config or {}).get("configurable", {})
    if any(
        item.value == {"pause_id": pause.id}
        and pause.interrupt_id in (None, item.id)
        and pause.checkpoint_id in (None, config.get("checkpoint_id"))
        for item in snapshot.interrupts
    ):
        return "interrupt"
    if (
        pause.checkpoint_id is None
        and pause.interrupt_id is None
        and not snapshot.interrupts
        and (
            prepared in snapshot.next
            or (review in snapshot.next and snapshot.values.get(key) == pause.id)
        )
    ):
        return "continue"
    return "incompatible"


def update_checkpoint(session, pause_id: int, lease: str | None, snapshot) -> str:  # noqa: ANN001
    """Use only the latest checkpoint. A consumed generation must never receive a second Command."""
    with session() as db:
        pause = db.scalar(
            select(DuplicatePause)
            .where(
                DuplicatePause.id == pause_id,
                DuplicatePause.lease == lease,
                DuplicatePause.completed_at.is_(None),
            )
            .with_for_update()
        )
        if pause is None:
            return "skip"
        interrupt = next(
            (item for item in snapshot.interrupts if item.value == {"pause_id": pause.id}), None
        )
        action = checkpoint_action(pause, snapshot)
        ready = resolve_obligations(db, pause)
        now = db.scalar(select(func.clock_timestamp()))
        if action == "finalize":
            pause.state, pause.completed_at, pause.available_at = "resumed", now, None
            pause.lease = None
            pause.diagnostic = None
            audit(db, pause, "resumed")
            result = "skip"
        elif action == "interrupt":
            assert interrupt is not None
            pause.interrupt_id = interrupt.id
            pause.checkpoint_id = snapshot.config["configurable"]["checkpoint_id"]
            pause.state = "waiting"
            if lease and ready:
                result = "resume"
            else:
                pause.lease = None
                pause.attempts = 0
                pause.available_at = now if ready else None
                result = "skip"
        elif action == "continue":
            result = "continue"
        else:
            pause.state, pause.diagnostic, pause.available_at = (
                "failed",
                "incompatible_checkpoint",
                None,
            )
            pause.lease = None
            audit(db, pause, "failed", diagnostic=pause.diagnostic)
            result = "skip"
        db.commit()
        return result


def defer_pause(session, pause_id: int, lease: str, diagnostic: str, *, busy: bool = False) -> None:  # noqa: ANN001
    with session() as db:
        pause = db.scalar(
            select(DuplicatePause)
            .where(
                DuplicatePause.id == pause_id,
                DuplicatePause.lease == lease,
            )
            .with_for_update()
        )
        if pause is not None:
            pause.diagnostic = diagnostic
            pause.available_at = db.scalar(select(func.clock_timestamp())) + RETRY_DELAY
            pause.lease = None
            if busy:
                pause.attempts -= 1
            else:
                audit(db, pause, "retry", diagnostic=diagnostic, attempts=pause.attempts)
            db.commit()


def reconcile(session, graph, config: dict, pause_id: int, lease: str) -> None:  # noqa: ANN001
    snapshot = graph.get_state(config)
    result = update_checkpoint(session, pause_id, lease, snapshot)
    if result == "skip":
        return
    if result == "continue":
        graph.invoke(None, config, durability="sync")
        result = update_checkpoint(session, pause_id, lease, graph.get_state(config))
    if result == "resume":
        graph.invoke(Command(resume={"pause_id": pause_id}), config, durability="sync")
        if update_checkpoint(session, pause_id, lease, graph.get_state(config)) != "skip":
            raise RuntimeError("Resume did not finalize the expected checkpoint generation")
