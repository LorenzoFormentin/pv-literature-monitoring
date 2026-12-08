"""The dashboard against PostgreSQL. Everything is rolled back."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session

from app import auth, case_routes, dashboard_routes
from app.audit import Event, record_event
from app.main import app
from app.models import Article, AuditEvent, Case, Product, SearchRun, Source

PASSPHRASE = "test-passphrase"
LONG_AGO = datetime(2000, 1, 1, tzinfo=UTC)
NOW = datetime.now(UTC) + timedelta(days=1)  # later than any run another test may have left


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

        for module in (auth, case_routes, dashboard_routes):
            monkeypatch.setattr(module, "get_session", rolled_back_session)
        with rolled_back_session() as session:
            # Searches of other tests must not be the "last" one, and a stage must start empty.
            session.execute(update(SearchRun).values(finished_at=LONG_AGO, started_at=LONG_AGO))
            session.execute(update(Source).values(active=False))
            session.commit()
            yield session
        transaction.rollback()


def client(role: str | None = "user") -> TestClient:
    http = TestClient(app)
    if role:
        body = {"passphrase": PASSPHRASE, "role": role}
        assert http.post("/auth/login", json=body).status_code == 200
    return http


def read(role: str = "user") -> dict:
    response = client(role).get("/dashboard")
    assert response.status_code == 200, response.text
    return response.json()


def codes(body: dict) -> list[str]:
    return [n["code"] for n in body["notices"]]


def run(db: Session, minutes: int, outcome: str | None, counts: dict | None = None) -> SearchRun:
    start = NOW + timedelta(minutes=minutes)
    row = SearchRun(
        trigger="manual",
        requested_by="user",
        started_at=start,
        finished_at=None if outcome is None else start + timedelta(seconds=30),
        outcome=outcome,
        counts=counts,
    )
    db.add(row)
    db.flush()
    return row


def consulted(db: Session, search: SearchRun, source: Source, outcome: str) -> None:
    record_event(
        db,
        Event(
            actor_type="agent",
            action="source.consulted",
            entity_id=str(source.id),
            search_run_id=search.id,
            new_value={"outcome": outcome},
            reason="test",
        ),
    )


def source(db: Session, name: str, active: bool = True) -> Source:
    row = Source(name=name, active=active)
    db.add(row)
    db.flush()
    return row


def articles(db: Session, status: str, number: int = 1) -> list[Article]:
    origin = db.scalars(select(Source)).first() or source(db, "Dashboard source", active=False)
    rows = [
        Article(
            source_id=origin.id,
            title=f"{status} {n}",
            discovered_at=datetime.now(UTC),
            status=status,
        )
        for n in range(number)
    ]
    db.add_all(rows)
    db.flush()
    return rows


def cases(db: Session, status: str, kind: str, number: int) -> None:
    [article] = articles(db, "cases_created")
    for _ in range(number):
        db.add(Case(article_id=article.id, type=kind, status=status, day_zero=date(2026, 12, 1)))
    db.flush()


def test_a_visitor_is_refused_and_both_roles_can_read(db: Session) -> None:
    assert client(None).get("/dashboard").status_code == 401
    read("user")
    read("superadmin")


def test_approved_this_week_uses_half_open_utc_week(db, monkeypatch):
    from app.models import CaseRevision, ClinicalDecision

    monday = datetime(2035, 1, 1, tzinfo=UTC)
    assert monday.weekday() == 0

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return (monday + timedelta(days=2)).astimezone(tz)

    monkeypatch.setattr(dashboard_routes, "datetime", FrozenDateTime)
    [article] = articles(db, "cases_created")
    for index, timestamp in enumerate(
        (
            monday - timedelta(microseconds=1),
            monday,
            monday + timedelta(days=7, microseconds=-1),
            monday + timedelta(days=7),
        )
    ):
        case = Case(
            article_id=article.id,
            type="possible_adverse_case",
            status="approved",
            day_zero=monday.date(),
        )
        db.add(case)
        db.flush()
        db.add(
            CaseRevision(
                case_id=case.id,
                version=1,
                schema_version="synthetic",
                actor_role="user",
                snapshot={},
            )
        )
        db.flush()
        db.add(
            ClinicalDecision(
                case_id=case.id,
                version=1,
                outcome="approved",
                previous_status="to_be_reviewed",
                actor_role="user",
                reason="Synthetic",
                key=f"synthetic-{index}",
                request_hash="a" * 64,
                facts={},
                created_at=timestamp,
            )
        )
    db.commit()
    assert read()["approved_this_week"] == 2


def test_legacy_case_types_are_not_counted_as_candidate_pairs(db: Session) -> None:
    cases(db, "to_be_reviewed", "possible_adverse_case", 2)
    cases(db, "to_be_reviewed", "possible_duplicate", 1)
    cases(db, "in_progress", "possible_adverse_case", 2)
    cases(db, "in_progress", "possible_duplicate", 1)  # not counted as a duplicate to review
    cases(db, "approved", "possible_adverse_case", 4)
    body = read()
    assert (body["to_be_reviewed"], body["to_be_reviewed_duplicates"], body["in_progress"]) == (
        3,
        0,
        3,
    )


def test_the_last_search_is_the_most_recent_one_whatever_its_outcome(db: Session) -> None:
    counts = {"new_articles": 17, "sources": 3, "sources_failed": 1, "screening_enabled": 0}
    run(db, 0, "succeeded", counts)
    body = read()["last_search"]
    assert (body["outcome"], body["new_articles"], body["sources"], body["sources_failed"]) == (
        "succeeded",
        17,
        3,
        1,
    )
    run(db, 5, "failed", {"new_articles": 0, "sources": 1, "sources_failed": 1})
    assert read()["last_search"]["outcome"] == "failed"
    running = run(db, 10, None)
    body = read()["last_search"]
    assert body["id"] == running.id and body["outcome"] is None and body["finished_at"] is None
    assert (body["new_articles"], body["sources"], body["sources_failed"]) == (None, None, None)


def test_with_no_search_there_is_no_last_search(db: Session) -> None:
    body = read()
    assert body["last_search"] is None and "search_in_progress" not in codes(body)


def test_a_search_in_progress_is_announced_and_the_failures_of_the_previous_one_remain(
    db: Session,
) -> None:
    run(db, 0, "failed")
    run(db, 5, None)
    assert codes(read())[:2] == ["search_failed", "search_in_progress"]


def test_a_failed_or_interrupted_search_is_a_notice_with_its_level(db: Session) -> None:
    run(db, 0, "failed")
    [notice] = [n for n in read()["notices"] if n["code"] == "search_failed"]
    assert notice["level"] == "error"
    run(db, 5, "interrupted")
    body = read()
    assert "search_failed" not in codes(body)  # only the last finished search counts
    [notice] = [n for n in body["notices"] if n["code"] == "search_interrupted"]
    assert notice["level"] == "warning"
    run(db, 10, "succeeded", {})
    assert not {"search_failed", "search_interrupted"} & set(codes(read()))


def test_the_sources_that_failed_in_the_last_finished_search_are_named(db: Session) -> None:
    good, bad_b, bad_a = source(db, "Good"), source(db, "Bad B"), source(db, "Bad A")
    old = run(db, 0, "succeeded", {})
    consulted(db, old, good, "failed")  # an older search: not shown
    last = run(db, 5, "succeeded", {})
    consulted(db, last, good, "succeeded")
    consulted(db, last, bad_b, "failed")
    consulted(db, last, bad_a, "failed")
    [notice] = [n for n in read()["notices"] if n["code"] == "sources_failed"]
    assert (notice["level"], notice["count"], notice["names"]) == ("warning", 2, ["Bad A", "Bad B"])
    run(db, 10, "succeeded", {})
    assert "sources_failed" not in codes(read())


def test_articles_waiting_for_a_stage_say_whether_it_was_on_at_the_last_search(db: Session) -> None:
    articles(db, "selected", 2)
    articles(db, "screened_in", 3)
    by_code = {n["code"]: n for n in read()["notices"]}
    assert (by_code["awaiting_screening"]["count"], by_code["awaiting_screening"]["enabled"]) == (
        2,
        None,
    )  # no search yet: not known
    assert by_code["awaiting_screening"]["level"] == "info"
    run(db, 0, "succeeded", {"screening_enabled": 0, "extraction_enabled": 1})
    by_code = {n["code"]: n for n in read()["notices"]}
    assert by_code["awaiting_screening"]["enabled"] is False
    assert (by_code["awaiting_extraction"]["count"], by_code["awaiting_extraction"]["enabled"]) == (
        3,
        True,
    )


def test_articles_to_be_retried_are_counted(db: Session) -> None:
    articles(db, "screening_failed", 2)
    articles(db, "extraction_failed", 1)
    by_code = {n["code"]: n for n in read()["notices"]}
    assert (by_code["screening_failed"]["count"], by_code["screening_failed"]["level"]) == (
        2,
        "warning",
    )
    assert by_code["extraction_failed"]["count"] == 1
    assert "awaiting_screening" not in by_code  # nothing waits: no notice


def test_the_setup_notices_are_for_the_super_admin_only(db: Session) -> None:
    assert {"no_active_source", "no_products"} <= set(codes(read("superadmin")))
    assert not {"no_active_source", "no_products"} & set(codes(read("user")))
    source(db, "Active source")
    db.add(Product(active_ingredient="examplamine", brand_names=[], synonyms=[]))
    db.flush()
    assert not {"no_active_source", "no_products"} & set(codes(read("superadmin")))


def test_notices_come_errors_first_and_with_everything_quiet_there_are_none(db: Session) -> None:
    source(db, "Quiet source")
    db.add(Product(active_ingredient="examplamine", brand_names=[], synonyms=[]))
    db.flush()
    assert read("superadmin")["notices"] == []
    articles(db, "selected")
    run(db, 0, "failed")
    levels = [n["level"] for n in read()["notices"]]
    assert levels == sorted(levels, key=["error", "warning", "info"].index)


def test_the_answer_holds_counts_and_source_names_only_and_reading_writes_no_audit(
    db: Session,
) -> None:
    http = client()
    before = db.scalar(select(func.count()).select_from(AuditEvent))
    body = http.get("/dashboard").json()
    assert set(body) == {
        "to_be_reviewed",
        "to_be_reviewed_duplicates",
        "duplicates",
        "cases_awaiting_duplicate_review",
        "cases_excluded_duplicate",
        "in_progress",
        "approved_this_week",
        "last_search",
        "notices",
    }
    assert db.scalar(select(func.count()).select_from(AuditEvent)) == before


def test_the_cases_list_takes_several_statuses_for_the_work_queue(db: Session) -> None:
    cases(db, "to_be_reviewed", "possible_adverse_case", 1)
    cases(db, "in_progress", "possible_adverse_case", 1)
    cases(db, "approved", "possible_adverse_case", 1)
    cases(db, "excluded_rejected", "possible_adverse_case", 0)
    http = client()
    both = http.get("/cases", params=[("status", "to_be_reviewed"), ("status", "in_progress")])
    assert sorted(r["status"] for r in both.json()["items"]) == ["in_progress", "to_be_reviewed"]
    one = http.get("/cases", params={"status": "approved"}).json()
    assert [r["status"] for r in one["items"]] == ["approved"]
    assert http.get("/cases", params=[("status", "approved"), ("status", "x")]).status_code == 422
    assert http.get("/cases").json()["total"] == 3
