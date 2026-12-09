"""The three Adverse events lists against PostgreSQL. Everything is rolled back."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, func, select
from sqlalchemy.orm import Session

from agent.priority_registry import active_rules
from app import auth, case_routes
from app.main import app
from app.models import Article, AuditEvent, Case, CaseField, CaseSchema, Journal, Source

PASSPHRASE = "test-passphrase"


def ago(days: int) -> date:
    return datetime.now(UTC).date() - timedelta(days=days)


def make_case(db: Session, article: Article, **values: object) -> Case:
    fields = {k: values.pop(k) for k in ("substance", "term") if k in values}
    case = Case(
        article_id=article.id,
        type=values.pop("type", "possible_adverse_case"),
        status=values.pop("status", "to_be_reviewed"),
        day_zero=values.pop("day_zero"),
        **values,
    )
    db.add(case)
    db.flush()
    keys = {"substance": "active_substance", "term": "reported_term"}
    for name, value in fields.items():
        field_id = db.scalar(select(CaseSchema.id).where(CaseSchema.field_key == keys[name]))
        db.add(CaseField(case_id=case.id, field_id=field_id, ai_value=value))
    db.flush()
    return case


@pytest.fixture
def world(engines: tuple[Engine, Engine], monkeypatch: pytest.MonkeyPatch) -> Iterator[dict]:
    monkeypatch.setenv("DEMO_PASSPHRASE", PASSPHRASE)
    monkeypatch.setenv("JWT_SECRET", "x" * 32)
    with engines[1].connect() as connection:
        transaction = connection.begin()

        @contextmanager
        def rolled_back_session() -> Iterator[Session]:
            with Session(connection, join_transaction_mode="create_savepoint") as session:
                yield session

        for module in (auth, case_routes):
            monkeypatch.setattr(module, "get_session", rolled_back_session)
        with rolled_back_session() as db:
            open_access = Source(
                name="List source A", source_type="journal", access_type="open_access"
            )
            paid = Source(name="List source B", source_type="bulletin", access_type="subscription")
            one, two = Journal(name="Journal One"), Journal(name="Journal_Two 50%")
            db.add_all([open_access, paid, one, two])
            db.flush()

            def article(title: str, source: Source, journal: Journal | None, authors: list[str]):
                row = Article(
                    source_id=source.id,
                    journal_id=journal.id if journal else None,
                    title=title,
                    authors=authors,
                    publication_year=2026,
                    discovered_at=datetime.now(UTC),
                    status="cases_created",
                )
                db.add(row)
                db.flush()
                return row

            a1 = article("Liver injury with cardioxetan", open_access, one, ["M. Rossi", "K. Lee"])
            a2 = article("Rash after neurovaline", paid, one, [])
            a3 = article("Headache in a cohort", open_access, two, ["P. Verdi"])
            a4 = article("Case with no journal", open_access, None, ["A. Bianchi"])
            c1 = make_case(
                db,
                a1,
                day_zero=ago(8),  # fatal, 8 days: 0.4 + 0.6 * 8 / 15 = 0.72, high
                seriousness="fatal_life_threatening",
                substance="cardioxetan",
                term="liver injury",
            )
            c2 = make_case(
                db,
                a1,
                day_zero=ago(38),
                seriousness="not_serious",
                status="approved",  # closed: no priority
                substance="cardioxetan",
                term="nausea",
            )
            c3 = make_case(
                db,
                a2,
                day_zero=ago(69),  # not stated counts as 0.5: 0.6 + 0.2 = 0.8, high
                status="in_progress",
                substance="neurovaline",
                term="skin rash",
            )
            c4 = make_case(db, a3, day_zero=ago(4), seriousness="other_serious")  # 0.36, medium
            c5 = make_case(
                db, a4, day_zero=ago(100), seriousness="not_serious", type="possible_duplicate"
            )  # 0.6, medium
            db.commit()
            yield {
                "db": db,
                "journals": (one, two),
                "articles": (a1, a2, a3, a4),
                "cases": (c1, c2, c3, c4, c5),
            }
        transaction.rollback()


def client(role: str | None = "user") -> TestClient:
    http = TestClient(app)
    if role:
        body = {"passphrase": PASSPHRASE, "role": role}
        assert http.post("/auth/login", json=body).status_code == 200
    return http


def ids(response) -> list[int]:
    assert response.status_code == 200, response.text
    return [row["id"] for row in response.json()["items"]]


def test_the_lists_need_a_signed_in_user_of_any_role(world: dict) -> None:
    for path in ("/cases", "/cases/by-journal", "/cases/by-article", "/cases/status-counts"):
        assert client(None).get(path).status_code == 401
        assert client("user").get(path).status_code == 200
        assert client("superadmin").get(path).status_code == 200


def test_events_come_newest_first_with_the_two_values_and_no_other_patient_data(
    world: dict,
) -> None:
    c1, c2, c3, c4, c5 = world["cases"]
    body = client().get("/cases").json()
    assert body["total"] == 5 and body["page"] == 1 and body["page_size"] == 25
    assert [row["id"] for row in body["items"]] == [c4.id, c1.id, c2.id, c3.id, c5.id]
    first = next(row for row in body["items"] if row["id"] == c1.id)
    assert first["substance"] == "cardioxetan" and first["event"] == "liver injury"
    assert first["journal_name"] == "Journal One" and first["source_type"] == "journal"
    assert set(first) == {
        "id", "article_id", "article_title", "article_original_title", "report_id",
        "journal_id", "journal_name", "source_type",
        "access_type", "substance", "event", "type", "status", "priority", "seriousness",
        "day_zero",
    }  # fmt: skip
    empty = next(row for row in body["items"] if row["id"] == c4.id)
    assert empty["substance"] is None and empty["event"] is None


def test_the_operator_value_wins_over_the_model_value(world: dict) -> None:
    c1 = world["cases"][0]
    field_id = world["db"].scalar(
        select(CaseSchema.id).where(CaseSchema.field_key == "reported_term")
    )
    row = world["db"].get(CaseField, (c1.id, field_id))
    row.operator_value = "hepatic failure"
    world["db"].flush()
    found = client().get("/cases", params={"q": "hepatic"}).json()["items"]
    assert [r["id"] for r in found] == [c1.id] and found[0]["event"] == "hepatic failure"


def test_filters(world: dict) -> None:
    c1, c2, c3, c4, c5 = world["cases"]
    one, two = world["journals"]
    a1 = world["articles"][0]
    http = client()

    def get(**params: object) -> list[int]:
        return sorted(ids(http.get("/cases", params=params)))

    assert get(type="possible_duplicate") == [c5.id]
    assert get(status="approved") == [c2.id]
    assert get(priority="high") == sorted([c1.id, c3.id])
    assert get(priority="medium") == sorted([c4.id, c5.id])
    assert get(priority="low") == []
    assert get(priority="not_stated") == [c2.id]  # closed cases have no priority
    assert get(seriousness="not_serious") == sorted([c2.id, c5.id])
    assert get(seriousness="not_stated") == [c3.id]
    assert get(journal_id=one.id) == sorted([c1.id, c2.id, c3.id])
    assert get(journal_id="none") == [c5.id]
    assert get(article_id=a1.id) == sorted([c1.id, c2.id])
    day_zero = {"day_zero_from": ago(38).isoformat(), "day_zero_to": ago(8).isoformat()}
    assert get(**day_zero) == sorted([c1.id, c2.id])
    assert get(status="to_be_reviewed", seriousness="other_serious", journal_id=two.id) == [c4.id]
    assert get(day_zero_from="2027-01-01") == []


@pytest.mark.parametrize(
    "params",
    [
        {"type": "other"},
        {"status": "deleted"},
        {"priority": "urgent"},
        {"journal_id": "abc"},
        {"journal_id": 0},
        {"article_id": 0},
        {"day_zero_from": "yesterday"},
        {"sort": "password"},
        {"sort": "id; drop table cases"},
        {"dir": "sideways"},
        {"page": 0},
        {"page_size": 0},
        {"page_size": 101},
        {"q": "x" * 101},
    ],
)
def test_values_outside_the_allowed_lists_are_refused(world: dict, params: dict) -> None:
    for path in ("/cases", "/cases/by-journal", "/cases/by-article"):
        assert client().get(path, params=params).status_code == 422, (path, params)


def test_search_by_text_and_by_case_number(world: dict) -> None:
    c1, c2, c3, c4, c5 = world["cases"]
    http = client()

    def found(q: str) -> list[int]:
        return sorted(ids(http.get("/cases", params={"q": q})))

    assert found("cardioxetan") == sorted([c1.id, c2.id])  # substance
    assert found("SKIN rash") == [c3.id]  # reported term, any case
    assert found("rossi") == sorted([c1.id, c2.id])  # author
    assert found("headache") == [c4.id]  # title
    assert found("journal one") == sorted([c1.id, c2.id, c3.id])  # journal
    assert found(f"AE-{c1.id:04d}") == [c1.id]
    assert found(f"ae{c1.id}") == [c1.id]
    assert found(str(c1.id)) == [c1.id]


def test_search_characters_are_plain_text(world: dict) -> None:
    c4 = world["cases"][3]
    http = client()
    for q in ("\\", "'; --", "J%e", "JournalXTwo", "Journal Two 5_%"):
        assert ids(http.get("/cases", params={"q": q})) == []
    # The journal of case 4 really contains a % and a _: they match as themselves, not as wildcards.
    for q in ("%", "_"):
        assert ids(http.get("/cases", params={"q": q})) == [c4.id]
    assert ids(http.get("/cases", params={"q": "Two 50%"})) == [c4.id]
    assert ids(http.get("/cases", params={"q": "Journal_Two"})) == [c4.id]
    assert len(ids(http.get("/cases", params={"q": "  "}))) == 5  # blank: no search


def test_sorting_and_paging(world: dict) -> None:
    c1, c2, c3, c4, c5 = world["cases"]
    http = client()
    by = lambda **p: ids(http.get("/cases", params=p))  # noqa: E731
    assert by(sort="day_zero", dir="asc") == [c5.id, c3.id, c2.id, c1.id, c4.id]
    assert by(sort="priority", dir="asc")[:2] == sorted([c1.id, c3.id])  # high first
    assert by(sort="priority", dir="asc")[2:4] == sorted([c4.id, c5.id])  # then medium
    assert by(sort="priority", dir="asc")[4] == c2.id  # closed last
    assert by(sort="seriousness", dir="asc")[0] == c1.id  # fatal first
    assert by(sort="seriousness", dir="asc")[-1] == c3.id  # not stated last
    assert by(sort="event", dir="asc")[0] == c1.id  # cardioxetan, then neurovaline; none last
    assert by(sort="id", dir="desc") == sorted([c1.id, c2.id, c3.id, c4.id, c5.id], reverse=True)
    first = http.get("/cases", params={"sort": "id", "dir": "asc", "page_size": 2}).json()
    second = http.get(
        "/cases", params={"sort": "id", "dir": "asc", "page_size": 2, "page": 2}
    ).json()
    assert first["total"] == second["total"] == 5
    assert [r["id"] for r in first["items"] + second["items"]] == sorted(
        r.id for r in world["cases"]
    )[:4]
    assert by(page=9) == []


def test_the_list_of_events_does_not_ask_the_database_once_per_row(world: dict) -> None:
    statements: list[str] = []
    engine = world["db"].get_bind()

    def count(conn, cursor, statement, *args):  # noqa: ANN001, ANN002, ANN202
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        assert len(ids(client().get("/cases", params={"page_size": 5}))) == 5
    finally:
        event.remove(engine, "before_cursor_execute", count)
    selects = [
        s for s in statements if s.lstrip().upper().startswith("SELECT") and "FROM cases" in s
    ]
    assert len(selects) == 2  # the count and the page


def test_by_journal_groups_counts_and_names_a_mixed_origin(world: dict) -> None:
    one, two = world["journals"]
    items = {r["journal_id"]: r for r in client().get("/cases/by-journal").json()["items"]}
    assert set(items) == {one.id, two.id, None}
    j1 = items[one.id]
    assert (j1["name"], j1["articles"], j1["events"]) == ("Journal One", 2, 3)
    assert j1["statuses"] == {
        "to_be_reviewed": 1, "in_progress": 1, "approved": 1,
        "excluded_rejected": 0, "excluded_duplicate": 0,
    }  # fmt: skip
    assert j1["latest_day_zero"] == ago(8).isoformat() and j1["mixed_kinds"] is True
    j2 = items[two.id]
    assert (j2["source_type"], j2["access_type"], j2["mixed_kinds"]) == (
        "journal",
        "open_access",
        False,
    )
    assert items[None]["name"] is None and items[None]["events"] == 1


def test_by_journal_filters_search_and_sort(world: dict) -> None:
    one, two = world["journals"]
    http = client()

    def journals(**params: object) -> list[int | None]:
        return [
            r["journal_id"] for r in http.get("/cases/by-journal", params=params).json()["items"]
        ]

    assert journals(status="approved") == [one.id]
    assert journals(q="50%") == [two.id]
    assert journals(sort="name", dir="asc")[0] == one.id
    assert journals(sort="events", dir="desc")[0] == one.id
    assert journals(sort="approved", dir="desc")[0] == one.id
    assert journals(journal_id="none") == [None]


def test_by_article_counts_and_authors(world: dict) -> None:
    a1, a2, a3, a4 = world["articles"]
    http = client()
    items = {r["article_id"]: r for r in http.get("/cases/by-article").json()["items"]}
    assert set(items) == {a1.id, a2.id, a3.id, a4.id}
    assert items[a1.id]["events"] == 2 and items[a1.id]["authors"] == ["M. Rossi", "K. Lee"]
    assert items[a1.id]["statuses"]["approved"] == 1 and items[a2.id]["authors"] == []
    assert items[a4.id]["journal_name"] is None and items[a1.id]["year"] == 2026
    titles = http.get("/cases/by-article", params={"sort": "title", "dir": "asc"}).json()["items"]
    assert titles[0]["title"] == "Case with no journal"
    found = http.get("/cases/by-article", params={"q": "lee"}).json()["items"]
    assert [r["article_id"] for r in found] == [a1.id]


def test_status_counts_ignore_the_status_filter_but_keep_the_others(world: dict) -> None:
    http = client()
    everything = http.get("/cases/status-counts").json()["counts"]
    assert everything == {
        "to_be_reviewed": 3, "in_progress": 1, "approved": 1,
        "excluded_rejected": 0, "excluded_duplicate": 0,
    }  # fmt: skip
    chosen = http.get(
        "/cases/status-counts",
        params={"status": "approved", "seriousness": "fatal_life_threatening"},
    )
    assert (
        chosen.json()["counts"]["to_be_reviewed"] == 1 and chosen.json()["counts"]["approved"] == 0
    )


def test_status_counts_follow_the_search_of_each_view(world: dict) -> None:
    http = client()
    subject = world["cases"][0]
    original = world["articles"][0].title
    title = "Synthetic revised search key"
    saved = http.patch(
        f"/cases/{subject.id}/draft",
        headers={"Idempotency-Key": "synthetic-citation-search"},
        json={"expected_version": 0, "citation": {"title": title}},
    )
    assert saved.status_code == 200
    assert ids(http.get("/cases", params={"q": title})) == [subject.id]
    for view, expected in (("event", 1), ("article", 0), ("journal", 0)):
        counted = http.get("/cases/status-counts", params={"view": view, "q": title})
        assert counted.status_code == 200 and counted.json()["counts"]["in_progress"] == expected
    grouped = http.get("/cases/by-article", params={"q": original})
    assert grouped.status_code == 200 and grouped.json()["items"][0]["title"] == original


def test_reading_writes_no_audit_event(world: dict) -> None:
    db = world["db"]
    http = client()  # signing in is audited, reading is not
    before = db.scalar(select(func.count()).select_from(AuditEvent))
    for path in ("/cases", "/cases/by-journal", "/cases/by-article", "/cases/status-counts"):
        assert http.get(path).status_code == 200
    assert db.scalar(select(func.count()).select_from(AuditEvent)) == before


def test_the_sql_priority_agrees_with_the_python_rule(world: dict) -> None:
    """Lists filter and sort on the SQL form; the detail shows the Python form (ADR 0027)."""
    db, article = world["db"], world["articles"][0]
    rules = active_rules(db)
    made = [
        make_case(db, article, day_zero=ago(days), seriousness=seriousness, status=status)
        for seriousness in (None, "fatal_life_threatening", "other_serious", "not_serious")
        for days in (0, 3, 6, 7, 8, 9, 15, 40)
        for status in ("to_be_reviewed", "in_progress", "approved")
    ]
    rows = dict(
        db.execute(select(Case.id, rules.sql()).where(Case.id.in_([c.id for c in made]))).all()
    )
    for case in made:
        expected = rules.priority_for(case.status, case.day_zero, case.seriousness)
        assert rows[case.id] == expected, (case.seriousness, case.day_zero, case.status)
