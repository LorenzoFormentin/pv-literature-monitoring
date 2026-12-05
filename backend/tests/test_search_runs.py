"""Search runs against PostgreSQL; the queue is replaced by a list. Everything is rolled back."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select, text, update
from sqlalchemy.orm import Session

from app import auth, search_run_routes, search_runs, worker
from app.audit import Event, record_event
from app.main import app
from app.models import AppSetting, AuditEvent, Product, SearchRun, Source
from app.search_runs import FREQUENCY_KEY, open_run, scheduled_run_due

PASSPHRASE = "test-passphrase"


@pytest.fixture
def db(engines: tuple[Engine, Engine], monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    monkeypatch.setenv("DEMO_PASSPHRASE", PASSPHRASE)
    monkeypatch.setenv("JWT_SECRET", "x" * 32)
    with engines[1].connect() as connection:
        transaction = connection.begin()

        @contextmanager
        def rolled_back_session() -> Iterator[Session]:
            with Session(connection, join_transaction_mode="create_savepoint") as session:
                yield session

        for module in (auth, search_run_routes, worker):
            monkeypatch.setattr(module, "get_session", rolled_back_session)
        with rolled_back_session() as session:
            session.execute(update(SearchRun).values(finished_at=datetime.now(UTC)))
            session.execute(update(SearchRun).values(trigger="manual"))
            # A search with a product and no source: nothing is contacted (test_agent_search).
            session.execute(update(Source).values(active=False))
            session.add(Product(active_ingredient="examplamine", brand_names=[], synonyms=[]))
            session.commit()
            yield session
        transaction.rollback()


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    jobs: list[int] = []
    monkeypatch.setattr(worker.run_search, "delay", jobs.append)
    monkeypatch.setattr(worker.finish, "delay", worker.finish)
    return jobs


def client(role: str | None) -> TestClient:
    http = TestClient(app)
    if role:
        body = {"passphrase": PASSPHRASE, "role": role}
        assert http.post("/auth/login", json=body).status_code == 200
    return http


def events(db: Session, run_id: int) -> list[tuple[str, str, str | None]]:
    rows = db.execute(
        select(AuditEvent.action, AuditEvent.actor_type, AuditEvent.reason)
        .where(AuditEvent.search_run_id == run_id)
        .order_by(AuditEvent.id)
    )
    return [tuple(row) for row in rows]


def test_only_a_super_admin_can_start_a_search(db: Session, queued: list[int]) -> None:
    assert client(None).post("/search-runs").status_code == 401
    assert client("user").post("/search-runs").status_code == 403
    assert queued == []


def test_manual_run_from_request_to_completion(db: Session, queued: list[int]) -> None:
    admin = client("superadmin")
    response = admin.post("/search-runs")
    assert response.status_code == 202
    run_id = response.json()["id"]
    assert queued == [run_id]
    assert admin.post("/search-runs").status_code == 409

    worker.run_search(run_id)
    worker.run_search(run_id)  # a redelivered job changes nothing

    state = client("user").get(f"/search-runs/{run_id}").json()
    assert state["outcome"] == "succeeded" and state["finished_at"]
    assert events(db, run_id) == [
        ("search_run.started", "user", None),
        ("search_run.completed", "system", None),
    ]
    assert admin.get("/search-runs/0").status_code == 404


def test_failing_job_closes_the_run(
    db: Session, queued: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id = client("superadmin").post("/search-runs").json()["id"]

    def broken(*_: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(worker, "start_search", broken)
    with pytest.raises(RuntimeError):
        worker.run_search(run_id)
    assert events(db, run_id)[-1] == ("search_run.completed", "system", "Job failed: RuntimeError")


def test_unreachable_queue_closes_the_run(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    def unreachable(run_id: int) -> None:
        raise ConnectionError

    monkeypatch.setattr(worker.run_search, "delay", unreachable)
    admin = client("superadmin")
    assert admin.post("/search-runs").status_code == 503
    assert admin.post("/search-runs").status_code == 503  # not 409: nothing was left open


def test_stale_run_is_closed_and_replaced(
    db: Session, queued: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = client("superadmin")
    first = admin.post("/search-runs").json()["id"]
    # Event times are set by the database, so the limit moves instead of the clock.
    monkeypatch.setattr(search_runs, "STALE_AFTER", timedelta(seconds=-60))
    assert admin.post("/search-runs").status_code == 202
    action, actor, reason = events(db, first)[-1]
    assert (action, actor) == ("search_run.completed", "system")
    assert reason.startswith("No progress for")


def test_scheduled_search_follows_the_configured_interval(db: Session, queued: list[int]) -> None:
    worker.check_schedule()
    worker.check_schedule()
    assert len(queued) == 1
    run_id = queued[0]
    worker.run_search(run_id)
    worker.check_schedule()
    assert len(queued) == 1
    assert events(db, run_id)[0] == ("search_run.started", "system", None)

    db.execute(
        update(SearchRun)
        .where(SearchRun.id == run_id)
        .values(started_at=datetime.now(UTC) - timedelta(days=2))
    )
    assert not scheduled_run_due(db)  # default: 7 days
    db.add(AppSetting(key=FREQUENCY_KEY, value=1))
    db.flush()
    assert scheduled_run_due(db)
    db.get(AppSetting, FREQUENCY_KEY).value = "daily"
    with pytest.raises(ValueError):
        scheduled_run_due(db)


def test_no_scheduled_search_without_monitored_products(
    db: Session, queued: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    db.execute(delete(Product))
    db.commit()
    warnings: list[str] = []
    monkeypatch.setattr(worker.logger, "warning", warnings.append)
    before = db.scalar(select(func.count()).select_from(AuditEvent))

    worker.check_schedule()

    assert queued == []
    assert db.scalar(select(func.count()).select_from(AuditEvent)) == before
    assert warnings == ["Scheduled search not started: no monitored products are configured"]

    db.add(Product(active_ingredient="examplamine", brand_names=[], synonyms=[]))
    db.commit()
    worker.check_schedule()  # still due: nothing was counted as done
    assert len(queued) == 1


def test_a_locked_run_can_still_be_referenced(engines: tuple[Engine, Engine]) -> None:
    """Two real connections: while the worker holds the run, another session records events."""
    with Session(engines[1]) as setup:
        run = SearchRun(trigger="manual", finished_at=datetime.now(UTC))
        setup.add(run)
        setup.commit()
        run_id = run.id
    try:
        with Session(engines[1]) as holder, Session(engines[1]) as other:
            open_run(holder, run_id)  # takes the lock
            other.execute(text("SET LOCAL lock_timeout = '2s'"))
            record_event(
                other,
                Event(
                    actor_type="system",
                    action="search_run.completed",
                    entity_id=str(run_id),
                    search_run_id=run_id,
                    new_value={"outcome": "succeeded"},
                ),
            )  # rolled back with the session
    finally:
        with Session(engines[1]) as cleanup:
            cleanup.execute(delete(SearchRun).where(SearchRun.id == run_id))
            cleanup.commit()
