"""Clinical and legacy pause recovery on the real PostgreSQL checkpointer."""

import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from types import ModuleType
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import func, select, text
from test_case_dedup import concurrent_sessions as concurrent_sessions
from test_postgres import new_case

from agent import duplicate_pause, graph
from agent.deps import Deps
from agent.graph_execution import ORPHAN
from app.clinical_decisions import Rejection, reject_case
from app.models import (
    Article,
    ArticleGraphExecution,
    AuditEvent,
    Case,
    DuplicateObligation,
    DuplicatePause,
    SearchRun,
)

MERGE = "526276bb5849885e243827881dc7e60731bb0fae"
RESUME_WORKER = """
import sys
from pathlib import Path
from threading import Event
from unittest.mock import patch
from agent import duplicate_pause, graph
from app.worker import poll_duplicate_resume as poll

stage, marker = sys.argv[1:]
def park():
    Path(marker).touch()
    Event().wait()

real_reconcile = graph.reconcile
real_review = graph._review_approval

class ObservedGraph:
    def __init__(self, compiled):
        self.compiled = compiled

    def get_state(self, config):
        state = self.compiled.get_state(config)
        if stage == "read":
            park()
        return state

    def invoke(self, command, config, **kwargs):
        if stage == "before_invoke":
            park()
        result = self.compiled.invoke(command, config, **kwargs)
        if stage == "persisted":
            park()
        return result

def reconcile(session, compiled, config, pause_id, lease):
    if stage == "claim":
        park()
    real_reconcile(session, ObservedGraph(compiled), config, pause_id, lease)

def review(state):
    result = real_review(state)
    if stage == "during_invoke":
        park()
    return result

with patch.object(graph, "reconcile", reconcile), patch.object(graph, "_review_approval", review):
    poll.run()
"""


@pytest.fixture
def recovery(concurrent_sessions, tmp_path, monkeypatch):
    sessions = concurrent_sessions
    url = sessions.kw["bind"].url
    settings = {
        "DB_HOST": url.host,
        "DB_PORT": str(url.port),
        "DB_NAME": url.database,
        "DB_USER": url.username,
        "DB_PASSWORD": url.password,
        "STORAGE_PATH": str(tmp_path),
    }
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    (tmp_path / "raw").mkdir()
    (tmp_path / "extracted").mkdir()
    (tmp_path / "raw" / "synthetic.pdf").write_bytes(b"synthetic fixture")
    deps = Deps(sessions, None, None, tmp_path, None, clinical_review_enabled=True)
    return deps, {**os.environ, **settings}, tmp_path


def fixture_article(deps, count=1):
    with deps.session.begin() as db:
        first = new_case(db)
        article_id = first.article_id
        ids = [first.id]
        for _ in range(count - 1):
            ids.append(new_case(db).id)
            db.get_one(Case, ids[-1]).article_id = article_id
        if count == 0:
            db.delete(first)
            ids.clear()
        article = db.get_one(Article, article_id)
        article.title = f"Synthetic recovery {uuid4()}"
        article.status = "selected"
        article.storage_path = "raw/synthetic.pdf"
        run = SearchRun(trigger="manual", finished_at=datetime.now(UTC), outcome="succeeded")
        db.add(run)
        db.flush()
        run_id = run.id
    (deps.storage_path / "extracted" / f"{article_id}.json").write_text("{}", encoding="utf-8")
    return article_id, run_id, ids


def config_for(article_id):
    return {"configurable": {"thread_id": str(article_id)}}


def initial_state(article_id, run_id, *, legacy=False):
    state = {
        "article_id": article_id,
        "search_run_id": run_id,
        "pdf_url": "",
        "stop": False,
        "duplicate_pause_id": None,
        "resumed_duplicate_pause_id": None,
    }
    return state if legacy else {**state, "review_flow_version": 2}


def start_checkpoint(deps, article_id, run_id, *, implementation=graph):
    config = config_for(article_id)
    with graph.checkpointer() as saver, graph.graph_execution(saver, article_id, run_id) as owned:
        assert owned
        compiled = implementation.build_graph(deps).compile(checkpointer=saver)
        compiled.invoke(
            initial_state(article_id, run_id, legacy=implementation is not graph),
            config,
            durability="sync",
        )
        state = compiled.get_state(config)
        for key in ("duplicate_pause_id", "clinical_pause_id"):
            if pause_id := state.values.get(key):
                duplicate_pause.update_checkpoint(deps.session, pause_id, None, state)
    return state


def snapshot(deps, article_id):
    with graph.checkpointer() as saver:
        return graph.build_graph(deps).compile(checkpointer=saver).get_state(config_for(article_id))


def make_due(deps, pause_id):
    with deps.session.begin() as db:
        db.get_one(DuplicatePause, pause_id).available_at = datetime.now(UTC) - timedelta(seconds=1)


def reject(deps, case_id):
    with deps.session.begin() as db:
        reject_case(
            db,
            case_id,
            "user",
            uuid4().hex,
            Rejection(expected_version=0, reason="Synthetic decision"),
        )


def approve(deps, case_id):
    from fastapi import HTTPException

    from app.clinical_decisions import Approval, approve_case
    from app.config import Settings

    settings = Settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32)
    approval = Approval(expected_version=0, justification="Synthetic approval", attested=True)
    with deps.session.begin() as db:
        with pytest.raises(HTTPException) as disclosure, db.begin_nested():
            approve_case(db, case_id, "user", uuid4().hex, approval, settings)
        approve_case(
            db,
            case_id,
            "user",
            uuid4().hex,
            approval.model_copy(
                update={"coverage_token": disclosure.value.detail["coverage_token"]}
            ),
            settings,
        )


def assert_resumed(deps, article_id, pause_id, cutoff, *, kind="clinical"):
    state = snapshot(deps, article_id)
    assert state.values[f"resumed_{kind}_pause_id"] == pause_id
    assert not state.next and not state.interrupts
    with deps.session() as db:
        pause = db.get_one(DuplicatePause, pause_id)
        assert pause.state == "resumed" and pause.created_at == cutoff
        assert pause.lease is None and pause.completed_at is not None
        assert (
            db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.entity_id == str(pause_id),
                    AuditEvent.action == "duplicate.pause_updated",
                    AuditEvent.new_value["outcome"].astext == "resumed",
                )
            )
            == 1
        )


@pytest.mark.parametrize("stage", ["claim", "read", "before_invoke", "during_invoke", "persisted"])
def test_real_process_killed_after_clinical_resume_claim(recovery, stage):
    deps, env, root = recovery
    article_id, run_id, [case_id] = fixture_article(deps)
    state = start_checkpoint(deps, article_id, run_id)
    pause_id = state.values["clinical_pause_id"]
    with deps.session() as db:
        cutoff = db.get_one(DuplicatePause, pause_id).created_at
    reject(deps, case_id)
    marker = root / "resume-boundary"
    with subprocess.Popen(
        [sys.executable, "-c", RESUME_WORKER, stage, str(marker)], env=env
    ) as worker:
        try:
            deadline = monotonic() + 15
            while not marker.exists():
                assert worker.poll() is None and monotonic() < deadline
                sleep(0.02)
            with deps.session() as db:
                pause = db.get_one(DuplicatePause, pause_id)
                assert pause.lease and pause.attempts == 1 and pause.completed_at is None
        finally:
            if worker.poll() is None:
                worker.kill()
            assert worker.wait(timeout=10) != 0
    before = snapshot(deps, article_id)
    consumed = before.values.get("resumed_clinical_pause_id") == pause_id
    assert consumed == (stage == "persisted")
    make_due(deps, pause_id)
    graph.resume_duplicate_review(deps)
    assert_resumed(deps, article_id, pause_id, cutoff)
    if consumed:
        assert snapshot(deps, article_id).config == before.config
    with deps.session() as db:
        obligations = db.scalars(
            select(DuplicateObligation).where(DuplicateObligation.pause_id == pause_id)
        ).all()
        assert [(row.clinical_case_id, row.resolution) for row in obligations] == [
            (case_id, "excluded_rejected")
        ]
        assert db.get_one(Case, case_id).status == "excluded_rejected"


@pytest.mark.parametrize("replaced", [False, True])
def test_real_checkpoint_disconnect_recovers_current_orphan(recovery, monkeypatch, replaced):
    deps, _, _ = recovery
    article_id, run_id, [case_id] = fixture_article(deps)
    seen = []

    def disconnect_before_cohort(*args):
        with deps.session() as db:
            owner = db.get_one(ArticleGraphExecution, article_id)
            pid, backend_start = owner.backend_pid, owner.backend_start
            assert (
                db.execute(
                    text("""
                SELECT 1 FROM pg_stat_activity WHERE pid = :pid AND backend_start = :start
                AND datname = current_database()
            """),
                    {"pid": pid, "start": backend_start},
                ).scalar()
                == 1
            )
            assert db.execute(ORPHAN).first() is None
            seen.append((pid, backend_start))
        with graph.checkpointer() as competing:
            with graph.graph_execution(competing, article_id, run_id) as owned:
                assert not owned
        with deps.session() as db:
            assert db.execute(
                text("SELECT pg_terminate_backend(:pid, 5000)"), {"pid": pid}
            ).scalar()
        saver.conn.execute("SELECT 1")
        raise AssertionError("Terminated connection still works")

    with monkeypatch.context() as patch:
        patch.setattr(graph, "prepare_clinical_pause", disconnect_before_cohort)
        with pytest.raises(psycopg.Error):
            with (
                graph.checkpointer() as saver,
                graph.graph_execution(saver, article_id, run_id) as owned,
            ):
                assert owned
                compiled = graph.build_graph(deps).compile(checkpointer=saver)
                compiled.invoke(
                    initial_state(article_id, run_id), config_for(article_id), durability="sync"
                )
    state = snapshot(deps, article_id)
    assert state.next == ("prepare_clinical_review",) and not state.interrupts
    with deps.session() as db:
        observed = db.execute(ORPHAN).one()
        assert tuple(observed[2:]) == seen[0]
        assert db.scalar(graph.active_pause(article_id, "clinical")) is None
    if replaced:
        with pytest.raises(RuntimeError, match="Synthetic replacement loss"):
            with (
                graph.checkpointer() as replacement,
                graph.graph_execution(replacement, article_id, run_id, orphan=seen[0]) as owned,
            ):
                assert owned
                raise RuntimeError("Synthetic replacement loss")
        with (
            graph.checkpointer() as stale,
            graph.graph_execution(stale, article_id, run_id, orphan=seen[0]) as owned,
        ):
            assert not owned
    graph.recover_review_boundary(deps)
    state = snapshot(deps, article_id)
    pause_id = state.values["clinical_pause_id"]
    assert state.interrupts[0].value == {"pause_id": pause_id}
    with deps.session() as db:
        pause = db.get_one(DuplicatePause, pause_id)
        assert pause.state == "waiting" and pause.lease is None
        assert db.get(ArticleGraphExecution, article_id) is None
        assert db.scalars(
            select(DuplicateObligation.clinical_case_id).where(
                DuplicateObligation.pause_id == pause_id
            )
        ).all() == [case_id]


def run_recovery_cli(env, pause_id):
    return subprocess.run(
        [sys.executable, "-m", "app.requeue_duplicate_pause", str(pause_id)],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )


def outcomes(db, pause_id, outcome):
    return db.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.action == "duplicate.pause_updated",
            AuditEvent.entity_id == str(pause_id),
            AuditEvent.new_value["outcome"].astext == outcome,
        )
    )


def test_exhausted_clinical_pause_accepts_decisions_and_recovers_via_cli(recovery, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from app.duplicate_decisions import DecisionRequest, decide
    from app.duplicate_detail import view
    from app.models import CaseDuplicateCandidate, ClinicalDecision

    deps, env, _ = recovery
    article_id, run_id, [accept, discard, excluded] = fixture_article(deps, count=3)
    with deps.session.begin() as db:
        db.get_one(Case, accept).synthetic_fixture = True
        external = new_case(db)
        external.status = "approved"
        external_id = external.id
    prepare = graph.prepare_clinical_pause

    def fail_after_prepare(*args):
        assert prepare(*args)
        raise RuntimeError("Synthetic clinical preparation failure")

    with monkeypatch.context() as fault:
        fault.setattr(graph, "prepare_clinical_pause", fail_after_prepare)
        with pytest.raises(RuntimeError, match="preparation failure"):
            start_checkpoint(deps, article_id, run_id)
        with deps.session() as db:
            pause = db.scalars(graph.active_pause(article_id, "clinical")).one()
            pause_id, cutoff = pause.id, pause.created_at
        for attempt in range(1, duplicate_pause.MAX_ATTEMPTS + 1):
            make_due(deps, pause_id)
            started = datetime.now(UTC)
            graph.resume_duplicate_review(deps)
            with deps.session() as db:
                pause = db.get_one(DuplicatePause, pause_id)
                assert pause.attempts == attempt and pause.lease is None
                assert pause.diagnostic == "RuntimeError"
                assert pause.available_at >= started + duplicate_pause.RETRY_DELAY
    make_due(deps, pause_id)
    for _ in range(2):
        graph.resume_duplicate_review(deps)
    with deps.session.begin() as db:
        pause = db.get_one(DuplicatePause, pause_id)
        assert pause.state == "failed" and pause.diagnostic == "attempts_exhausted"
        assert pause.available_at is None and outcomes(db, pause_id, "failed") == 1
        assert pause.created_at == cutoff
        candidate = CaseDuplicateCandidate(
            case_low_id=excluded,
            case_high_id=external_id,
            origin_case_id=excluded,
        )
        db.add(candidate)
        db.flush()
        duplicate = DecisionRequest(
            outcome="confirmed",
            excluded_case_id=excluded,
            justification="Synthetic exclusion",
            review_version=view(db, "case", candidate).review_version,
        )
        decide(db, "case", candidate.id, "user", uuid4().hex, duplicate)
    reject(deps, discard)
    approve(deps, accept)
    with deps.session() as db:
        assert db.get_one(DuplicatePause, pause_id).state == "failed"
    missing = run_recovery_cli(env, 9999999)
    assert missing.returncode == 2 and "Expected a failed" in missing.stderr
    with graph.checkpointer() as saver, graph.graph_execution(saver, article_id, run_id) as owned:
        assert owned
        busy = run_recovery_cli(env, pause_id)
        assert busy.returncode == 2 and "live checkpointer session" in busy.stderr
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(run_recovery_cli, env, pause_id) for _ in range(2)]
        results = sorted((item.result(timeout=20) for item in requests), key=lambda r: r.returncode)
    assert results[0].returncode == 0 and f"Queued pause {pause_id}" in results[0].stdout
    assert results[1].returncode == 2
    assert run_recovery_cli(env, pause_id).returncode == 2
    with deps.session() as db:
        pause = db.get_one(DuplicatePause, pause_id)
        assert pause.state == "recovering" and pause.attempts == 0 and pause.created_at == cutoff
    graph.resume_duplicate_review(deps)
    assert_resumed(deps, article_id, pause_id, cutoff)
    assert run_recovery_cli(env, pause_id).returncode == 2
    with deps.session() as db:
        assert db.get_one(ClinicalDecision, accept).outcome == "approved"
        assert db.get_one(ClinicalDecision, discard).outcome == "excluded_rejected"
        assert db.get_one(Case, excluded).status == "excluded_duplicate"
        assert set(
            db.scalars(
                select(DuplicateObligation.resolution).where(
                    DuplicateObligation.pause_id == pause_id
                )
            )
        ) == {"approved", "excluded_rejected", "excluded_duplicate"}
        assert outcomes(db, pause_id, "requeued") == 1


def legacy_module(path):
    source = subprocess.run(
        ["git", "show", f"{MERGE}:backend/agent/{path}.py"],
        capture_output=True,
        check=True,
    ).stdout
    module = ModuleType(f"t23_{path}")
    exec(compile(source, f"{MERGE}:{path}.py", "exec"), vars(module))
    return module


@pytest.mark.parametrize(
    "stage", ["preparing", "consumed", "exhausted", "incompatible", "orphan", "closed"]
)
def test_t23_checkpoint_matrix(recovery, monkeypatch, stage):
    from fastapi.testclient import TestClient
    from langgraph.types import Command

    from app import auth, case_routes
    from app.duplicate_decisions import DecisionRequest, decide
    from app.duplicate_detail import view
    from app.main import app
    from app.models import CaseDuplicateCandidate

    deps, env, _ = recovery
    legacy = legacy_module("graph")
    pauses = legacy_module("duplicate_pause")
    for name in ("prepare_pause", "update_checkpoint", "reconcile", "claim_pause", "defer_pause"):
        setattr(legacy, name, getattr(pauses, name))
    article_id, run_id, [case_id] = fixture_article(deps)
    if stage not in {"closed", "orphan"}:
        with deps.session.begin() as db:
            peer = new_case(db)
            candidate = CaseDuplicateCandidate(
                case_low_id=case_id, case_high_id=peer.id, origin_case_id=case_id
            )
            db.add(candidate)
            db.flush()
            candidate_id = candidate.id
    config = config_for(article_id)
    if stage in {"preparing", "orphan"}:

        def stop_preparation(*args):
            if stage == "preparing":
                assert pauses.prepare_pause(*args)
            raise RuntimeError("T23 interruption at preparation")

        with monkeypatch.context() as fault:
            fault.setattr(legacy, "prepare_pause", stop_preparation)
            with pytest.raises(RuntimeError, match="T23 interruption"):
                start_checkpoint(deps, article_id, run_id, implementation=legacy)
        assert snapshot(deps, article_id).next == ("prepare_duplicate_review",)
    else:
        start_checkpoint(deps, article_id, run_id, implementation=legacy)
    if stage in {"closed", "orphan"}:
        old = snapshot(deps, article_id)
        graph.resume_duplicate_review(deps)
        state = snapshot(deps, article_id)
        assert not state.next and not state.interrupts
        if stage == "closed":
            assert state.config == old.config
        with deps.session() as db:
            assert db.scalar(graph.active_pause(article_id, "clinical")) is None
        monkeypatch.setenv("DEMO_PASSPHRASE", "synthetic-legacy")
        monkeypatch.setenv("JWT_SECRET", "x" * 32)
        monkeypatch.setattr(auth, "get_session", deps.session)
        monkeypatch.setattr(case_routes, "get_session", deps.session)
        with TestClient(app) as client:
            path = f"/cases/{case_id}/draft"
            assert client.get(path).status_code == 401
            response = client.post(
                "/auth/login", json={"passphrase": "synthetic-legacy", "role": "user"}
            )
            assert response.status_code == 200
            draft = client.get(path)
            assert draft.status_code == 200 and draft.json()["case"]["status"] == "to_be_reviewed"
            edited = client.patch(
                path,
                headers={"Idempotency-Key": uuid4().hex},
                json={
                    "expected_version": 0,
                    "citation": {"title": "Synthetic legacy correction"},
                    "reason": "Synthetic correction",
                },
            )
            assert edited.status_code == 200 and edited.json()["version"] == 1
        assert snapshot(deps, article_id).config == state.config
        return
    with deps.session.begin() as db:
        pause = db.scalars(graph.active_pause(article_id, "duplicate")).one()
        pause_id, cutoff = pause.id, pause.created_at
        if stage == "incompatible":
            pause.checkpoint_id = "00000000-0000-0000-0000-000000000000"
    if stage == "consumed":
        with deps.session.begin() as db:
            candidate = db.get_one(CaseDuplicateCandidate, candidate_id)
            decision = DecisionRequest(
                outcome="dismissed",
                justification="Synthetic legacy dismissal",
                review_version=view(db, "case", candidate).review_version,
            )
            decide(db, "case", candidate_id, "user", uuid4().hex, decision)
        with graph.checkpointer() as saver:
            compiled = legacy.build_graph(deps).compile(checkpointer=saver)
            compiled.invoke(Command(resume={"pause_id": pause_id}), config, durability="sync")
        consumed = snapshot(deps, article_id)
        assert consumed.values["resumed_duplicate_pause_id"] == pause_id
    if stage == "preparing":
        graph.resume_duplicate_review(deps)
        assert snapshot(deps, article_id).interrupts[0].value == {"pause_id": pause_id}
        with deps.session() as db:
            assert db.get_one(DuplicatePause, pause_id).created_at == cutoff
        return
    if stage in {"exhausted", "incompatible"}:
        with deps.session.begin() as db:
            pause = db.get_one(DuplicatePause, pause_id)
            # Keep the actual T23 checkpoint. The synthetic row models an expired final claim.
            if stage == "exhausted":
                pause.attempts = duplicate_pause.MAX_ATTEMPTS
                pause.lease = uuid4().hex
            pause.state = "preparing"
        make_due(deps, pause_id)
        graph.resume_duplicate_review(deps)
        with deps.session() as db:
            pause = db.get_one(DuplicatePause, pause_id)
            assert pause.state == "failed" and pause.lease is None
            assert outcomes(db, pause_id, "failed") == 1
        result = run_recovery_cli(env, pause_id)
        assert result.returncode == (2 if stage == "incompatible" else 0)
        if stage == "incompatible":
            assert "incompatible" in result.stderr.lower()
        return
    make_due(deps, pause_id)
    graph.resume_duplicate_review(deps)
    assert_resumed(deps, article_id, pause_id, cutoff, kind="duplicate")
    assert snapshot(deps, article_id).config == consumed.config


def test_expired_clinical_final_claim_fails_once(recovery):
    deps, env, _ = recovery
    article_id, run_id, [case_id] = fixture_article(deps)
    state = start_checkpoint(deps, article_id, run_id)
    pause_id = state.values["clinical_pause_id"]
    reject(deps, case_id)
    first = duplicate_pause.claim_pause(deps.session)
    assert first[0] == pause_id and duplicate_pause.claim_pause(deps.session) is None
    refused = run_recovery_cli(env, pause_id)
    assert refused.returncode == 2 and "without a live lease" in refused.stderr
    previous = first
    for _ in range(1, duplicate_pause.MAX_ATTEMPTS):
        make_due(deps, pause_id)
        current = duplicate_pause.claim_pause(deps.session)
        assert current[0] == pause_id and current[-1] != previous[-1]
        assert (
            duplicate_pause.update_checkpoint(deps.session, pause_id, previous[-1], state) == "skip"
        )
        duplicate_pause.defer_pause(deps.session, pause_id, previous[-1], "obsolete")
        previous = current
    make_due(deps, pause_id)
    assert duplicate_pause.claim_pause(deps.session) is None
    assert duplicate_pause.claim_pause(deps.session) is None
    assert duplicate_pause.update_checkpoint(deps.session, pause_id, previous[-1], state) == "skip"
    with deps.session() as db:
        pause = db.get_one(DuplicatePause, pause_id)
        assert pause.state == "failed" and pause.lease is None
        assert pause.diagnostic == "attempts_exhausted" and pause.available_at is None
        assert outcomes(db, pause_id, "failed") == 1 and outcomes(db, pause_id, "retry") == 0
    assert snapshot(deps, article_id).config == state.config


def test_cli_refuses_incompatible_clinical_checkpoint(recovery):
    deps, env, _ = recovery
    article_id, run_id, [case_id] = fixture_article(deps)
    state = start_checkpoint(deps, article_id, run_id)
    pause_id = state.values["clinical_pause_id"]
    with deps.session.begin() as db:
        pause = db.get_one(DuplicatePause, pause_id)
        pause.checkpoint_id = str(uuid4())
        mismatched = pause.checkpoint_id
    reject(deps, case_id)
    graph.resume_duplicate_review(deps)
    refused = run_recovery_cli(env, pause_id)
    assert refused.returncode == 2 and "Incompatible checkpoint" in refused.stderr
    assert snapshot(deps, article_id).config == state.config
    with deps.session() as db:
        pause = db.get_one(DuplicatePause, pause_id)
        assert pause.state == "failed" and pause.diagnostic == "incompatible_checkpoint"
        assert pause.checkpoint_id == mismatched and pause.available_at is None
        assert outcomes(db, pause_id, "failed") == 1 and outcomes(db, pause_id, "requeued") == 0


@pytest.mark.parametrize("stage", ["register_interrupt", "finalize_consumed"])
def test_clinical_checkpoint_recovers_after_application_update_failure(
    recovery, monkeypatch, stage
):
    deps, env, _ = recovery
    article_id, run_id, [case_id] = fixture_article(deps)
    if stage == "register_interrupt":

        def fail_registration(*args):
            raise RuntimeError("Synthetic interrupt registration failure")

        with monkeypatch.context() as fault:
            fault.setattr(duplicate_pause, "update_checkpoint", fail_registration)
            with pytest.raises(RuntimeError, match="interrupt registration failure"):
                start_checkpoint(deps, article_id, run_id)
        state = snapshot(deps, article_id)
        pause_id = state.values["clinical_pause_id"]
        with deps.session() as db:
            pause = db.get_one(DuplicatePause, pause_id)
            assert pause.state == "preparing" and pause.checkpoint_id is None
            cutoff = pause.created_at
        assert state.interrupts[0].value == {"pause_id": pause_id}
        graph.resume_duplicate_review(deps)
        with deps.session() as db:
            pause = db.get_one(DuplicatePause, pause_id)
            assert pause.state == "waiting" and pause.attempts == 0
            assert pause.checkpoint_id == state.config["configurable"]["checkpoint_id"]
        reject(deps, case_id)
        graph.resume_duplicate_review(deps)
        assert_resumed(deps, article_id, pause_id, cutoff)
        return

    state = start_checkpoint(deps, article_id, run_id)
    pause_id = state.values["clinical_pause_id"]
    with deps.session() as db:
        cutoff = db.get_one(DuplicatePause, pause_id).created_at
    reject(deps, case_id)
    update = duplicate_pause.update_checkpoint

    def fail_finalization(session, generation, lease, state):
        if state.values.get("resumed_clinical_pause_id") == generation:
            raise RuntimeError("Synthetic finalization failure")
        return update(session, generation, lease, state)

    with monkeypatch.context() as fault:
        fault.setattr(duplicate_pause, "update_checkpoint", fail_finalization)
        for _ in range(duplicate_pause.MAX_ATTEMPTS):
            make_due(deps, pause_id)
            graph.resume_duplicate_review(deps)
        make_due(deps, pause_id)
        graph.resume_duplicate_review(deps)
    consumed = snapshot(deps, article_id)
    assert consumed.values["resumed_clinical_pause_id"] == pause_id
    with deps.session() as db:
        pause = db.get_one(DuplicatePause, pause_id)
        assert pause.state == "failed" and outcomes(db, pause_id, "failed") == 1
    result = run_recovery_cli(env, pause_id)
    assert result.returncode == 0 and f"Queued pause {pause_id}" in result.stdout
    graph.resume_duplicate_review(deps)
    assert_resumed(deps, article_id, pause_id, cutoff)
    assert snapshot(deps, article_id).config == consumed.config


@pytest.mark.parametrize(
    "report_state", ["pending", "generating", "failed", "exhausted", "requeued"]
)
def test_clinical_resume_does_not_wait_for_word(recovery, report_state):
    from app.case_reports import requeue_report
    from app.models import CaseReport, ClinicalDecision

    deps, _, root = recovery
    article_id, run_id, [case_id] = fixture_article(deps)
    with deps.session.begin() as db:
        db.get_one(Case, case_id).synthetic_fixture = True
    state = start_checkpoint(deps, article_id, run_id)
    pause_id = state.values["clinical_pause_id"]
    approve(deps, case_id)
    with deps.session.begin() as db:
        report = db.scalars(select(CaseReport).where(CaseReport.case_id == case_id)).one()
        if report_state == "generating":
            report.state, report.lease = "generating", uuid4().hex
        if report_state in {"failed", "exhausted", "requeued"}:
            report.state = "failed"
            report.diagnostic = "attempts_exhausted" if report_state == "exhausted" else "OSError"
            report.attempts = 3
        report_id = requeue_report(db, report.id, root) if report_state == "requeued" else report.id
        expected = db.get_one(CaseReport, report_id).state
        cutoff = db.get_one(DuplicatePause, pause_id).created_at
    graph.resume_duplicate_review(deps)
    assert_resumed(deps, article_id, pause_id, cutoff)
    with deps.session() as db:
        report = db.get_one(CaseReport, report_id)
        assert report.state == expected and report.storage_key is None
        assert db.get_one(ClinicalDecision, case_id).outcome == "approved"


@pytest.mark.parametrize("count", [0, 1])
def test_no_clinical_pause_without_open_cases(recovery, count):
    deps, _, _ = recovery
    article_id, run_id, cases = fixture_article(deps, count=count)
    if cases:
        reject(deps, cases[0])
    state = start_checkpoint(deps, article_id, run_id)
    assert not state.next and not state.interrupts
    with deps.session() as db:
        assert db.scalar(graph.active_pause(article_id, "clinical")) is None


def test_duplicate_then_clinical_keeps_cohort_at_cutoff(recovery):
    from fastapi import HTTPException

    from app.duplicate_decisions import DecisionRequest, decide
    from app.duplicate_detail import view
    from app.models import CaseDuplicateCandidate

    def candidate_for(case_id):
        with deps.session.begin() as db:
            peer = new_case(db)
            candidate = CaseDuplicateCandidate(
                case_low_id=case_id, case_high_id=peer.id, origin_case_id=case_id
            )
            db.add(candidate)
            db.flush()
            return candidate.id

    def dismiss(candidate_id):
        with deps.session.begin() as db:
            candidate = db.get_one(CaseDuplicateCandidate, candidate_id)
            decision = DecisionRequest(
                outcome="dismissed",
                justification="Synthetic dismissal",
                review_version=view(db, "case", candidate).review_version,
            )
            decide(db, "case", candidate_id, "user", uuid4().hex, decision)

    deps, _, _ = recovery
    article_id, run_id, [early, remaining] = fixture_article(deps, count=2)
    reject(deps, early)
    initial_candidate = candidate_for(remaining)
    early_state = start_checkpoint(deps, article_id, run_id)
    duplicate_id = early_state.values["duplicate_pause_id"]
    assert early_state.interrupts[0].value == {"pause_id": duplicate_id}
    assert not early_state.values.get("clinical_pause_id")
    dismiss(initial_candidate)
    graph.resume_duplicate_review(deps)
    clinical = snapshot(deps, article_id)
    clinical_id = clinical.values["clinical_pause_id"]
    assert clinical_id != duplicate_id and clinical.interrupts[0].value == {"pause_id": clinical_id}
    assert clinical.values["resumed_duplicate_pause_id"] == duplicate_id
    with deps.session.begin() as db:
        assert db.get_one(DuplicatePause, duplicate_id).state == "resumed"
        cutoff = db.get_one(DuplicatePause, clinical_id).created_at
        newcomer = new_case(db)
        newcomer.article_id = article_id
        new_id = newcomer.id
    late_candidate = candidate_for(remaining)
    with pytest.raises(HTTPException) as blocked:
        reject(deps, remaining)
    assert blocked.value.status_code == 409
    graph.resume_duplicate_review(deps)
    assert snapshot(deps, article_id).config == clinical.config
    dismiss(late_candidate)
    reject(deps, remaining)
    graph.resume_duplicate_review(deps)
    assert_resumed(deps, article_id, clinical_id, cutoff)
    with deps.session() as db:
        obligations = db.execute(
            select(DuplicateObligation.clinical_case_id, DuplicateObligation.resolution)
            .where(DuplicateObligation.pause_id == clinical_id)
            .order_by(DuplicateObligation.clinical_case_id)
        ).all()
        assert obligations == [(early, "excluded_rejected"), (remaining, "excluded_rejected")]
        assert db.get_one(Case, new_id).status == "to_be_reviewed"


def test_obsolete_duplicate_lease_cannot_start_clinical_continuation(recovery, monkeypatch):
    from app.duplicate_decisions import DecisionRequest, decide
    from app.duplicate_detail import view
    from app.models import CaseDuplicateCandidate

    deps, _, _ = recovery
    article_id, run_id, [case_id] = fixture_article(deps)
    with deps.session.begin() as db:
        peer = new_case(db)
        candidate = CaseDuplicateCandidate(
            case_low_id=case_id, case_high_id=peer.id, origin_case_id=case_id
        )
        db.add(candidate)
        db.flush()
        candidate_id = candidate.id
    initial = start_checkpoint(deps, article_id, run_id)
    pause_id = initial.values["duplicate_pause_id"]
    with deps.session.begin() as db:
        candidate = db.get_one(CaseDuplicateCandidate, candidate_id)
        request = DecisionRequest(
            outcome="dismissed",
            justification="Synthetic dismissal",
            review_version=view(db, "case", candidate).review_version,
        )
        decide(db, "case", candidate_id, "user", uuid4().hex, request)

    def stop_before_clinical(*args):
        raise RuntimeError("Synthetic failure before clinical cohort")

    with monkeypatch.context() as fault:
        fault.setattr(graph, "prepare_clinical_pause", stop_before_clinical)
        graph.resume_duplicate_review(deps)
    before = snapshot(deps, article_id)
    assert before.values["resumed_duplicate_pause_id"] == pause_id
    assert before.next == ("prepare_clinical_review",)
    make_due(deps, pause_id)
    obsolete = duplicate_pause.claim_pause(deps.session)[-1]
    make_due(deps, pause_id)
    current = duplicate_pause.claim_pause(deps.session)[-1]
    assert obsolete != current
    with graph.checkpointer() as saver, graph.graph_execution(saver, article_id, run_id) as owned:
        assert owned
        compiled = graph.build_graph(deps).compile(checkpointer=saver)
        duplicate_pause.reconcile(
            deps.session, compiled, config_for(article_id), pause_id, obsolete
        )
        assert compiled.get_state(config_for(article_id)).config == before.config
        with deps.session() as db:
            assert db.scalar(graph.active_pause(article_id, "clinical")) is None
        duplicate_pause.reconcile(deps.session, compiled, config_for(article_id), pause_id, current)
    after = snapshot(deps, article_id)
    assert after.values["resumed_duplicate_pause_id"] == pause_id
    assert after.interrupts[0].value == {"pause_id": after.values["clinical_pause_id"]}


@pytest.mark.skipif(not os.getenv("TEST_PAUSE_REDIS_URL"), reason="Requires isolated Redis")
def test_real_celery_consumes_clinical_resume(recovery):
    from celery import Celery

    deps, env, _ = recovery
    article_id, run_id, [case_id] = fixture_article(deps)
    state = start_checkpoint(deps, article_id, run_id)
    pause_id = state.values["clinical_pause_id"]
    reject(deps, case_id)
    with deps.session() as db:
        cutoff = db.get_one(DuplicatePause, pause_id).created_at
    broker = env["TEST_PAUSE_REDIS_URL"]
    queue = f"synthetic-clinical-{uuid4().hex}"
    command = [
        sys.executable,
        "-m",
        "celery",
        "-A",
        "app.worker.celery_app",
        "worker",
        "--pool=solo",
        "--concurrency=1",
        "-Q",
        queue,
        "--loglevel=WARNING",
    ]
    with subprocess.Popen(command, env={**env, "REDIS_URL": broker}) as worker:
        try:
            with Celery(broker=broker) as sender:
                sender.send_task("duplicates.resume", queue=queue, ignore_result=True)
            deadline = monotonic() + 30
            while True:
                with deps.session() as db:
                    if db.get_one(DuplicatePause, pause_id).state == "resumed":
                        break
                assert worker.poll() is None and monotonic() < deadline
                sleep(0.1)
            assert_resumed(deps, article_id, pause_id, cutoff)
        finally:
            if worker.poll() is None:
                worker.kill()
                worker.wait(timeout=10)
