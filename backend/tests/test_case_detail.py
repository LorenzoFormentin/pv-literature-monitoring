"""The detail of a case against PostgreSQL. Everything is rolled back."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, func, select
from sqlalchemy.orm import Session

from app import auth, case_routes
from app.case_detail import doi_of, safe_url
from app.main import app
from app.models import (
    Article,
    AuditEvent,
    Case,
    CaseField,
    CaseSchema,
    Journal,
    ScreeningResult,
    Source,
)

PASSPHRASE = "test-passphrase"
DAY_ZERO = datetime.now(UTC).date() - timedelta(days=10)


def block(index: int, text: str, *pages: int) -> dict[str, Any]:
    locations = [
        {"page": page, "left": 1.0, "top": 2.0, "right": 3.0, "bottom": 4.0} for page in pages
    ]
    return {"block_index": index, "text": text, "locations": locations}


def put(db: Session, case: Case, key: str, value: Any, passage: Any = None, **more: Any) -> None:
    field_id = db.scalar(select(CaseSchema.id).where(CaseSchema.field_key == key))
    db.add(CaseField(case_id=case.id, field_id=field_id, ai_value=value, passage=passage, **more))
    db.flush()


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
            source = Source(name="Detail source", source_type="journal", access_type="subscription")
            journal = Journal(name="Journal Detail")
            db.add_all([source, journal])
            db.flush()
            article = Article(
                source_id=source.id,
                journal_id=journal.id,
                title="Hepatotoxicity during cardioxetan therapy",
                authors=["M. Rossi", "L. Bianchi"],
                publication_year=2026,
                volume="12",
                pages="12-15",
                doi="https://doi.org/10.0000/jb.2026.09.012",
                url="https://journal.example/articles/1",
                discovered_at=datetime(2026, 11, 26, 7, 0, tzinfo=UTC),
                status="cases_created",
            )
            db.add(article)
            db.flush()
            case = Case(
                article_id=article.id,
                type="possible_adverse_case",
                status="to_be_reviewed",
                seriousness="fatal_life_threatening",
                day_zero=DAY_ZERO,
            )
            db.add(case)
            db.flush()
            put(db, case, "patient_age", "67 years", [block(1, "A 67-year-old woman", 3)])
            put(db, case, "active_substance", "cardioxetan", [block(2, "took cardioxetan", 3, 4)])
            term = [block(5, "liver injury", 4), block(2, "took cardioxetan", 3, 4)]
            put(db, case, "reported_term", "liver injury", term)
            put(db, case, "meddra_preferred_term", "Hepatotoxicity", term)
            put(
                db,
                case,
                "seriousness",
                "fatal_life_threatening",
                [block(6, "admitted to hospital", 4)],
            )
            put(db, case, "patient_sex", None)  # not reported: no value, no passage
            db.commit()
            yield {"db": db, "case": case, "article": article, "source": source}
        transaction.rollback()


def client(role: str | None = "user") -> TestClient:
    http = TestClient(app)
    if role:
        body = {"passphrase": PASSPHRASE, "role": role}
        assert http.post("/auth/login", json=body).status_code == 200
    return http


def get(world: dict) -> dict:
    response = client().get(f"/cases/{world['case'].id}")
    assert response.status_code == 200, response.text
    return response.json()


def field(body: dict, key: str) -> dict:
    return next(f for f in body["fields"] if f["key"] == key)


def test_both_roles_can_read_and_a_visitor_cannot(world: dict) -> None:
    path = f"/cases/{world['case'].id}"
    assert client(None).get(path).status_code == 401
    assert client("user").get(path).status_code == 200
    assert client("superadmin").get(path).status_code == 200


@pytest.mark.parametrize(
    "case_id", ["999999999", "abc", "-1", "0", "1.5", "1e3", "٣", str(2**63), "9" * 400, "%20"]
)
def test_an_unknown_or_unusable_id_is_not_found_and_says_nothing_else(
    world: dict, case_id: str
) -> None:
    response = client().get(f"/cases/{case_id}")
    assert response.status_code == 404 and response.json() == {"detail": "Case not found"}


def test_the_case_the_article_and_the_origin(world: dict) -> None:
    body = get(world)
    assert body["case"] == {
        "id": world["case"].id,
        "type": "possible_adverse_case",
        "status": "to_be_reviewed",
        "priority": "high",  # fatal and ten days old: 0.4 + 0.6 * 10 / 15 = 0.8
        "seriousness": "fatal_life_threatening",
        "day_zero": DAY_ZERO.isoformat(),
        "rejection_reason": None,
        "report_id": None,
    }
    article = body["article"]
    assert article["title"] == "Hepatotoxicity during cardioxetan therapy"
    assert article["authors"] == ["M. Rossi", "L. Bianchi"]
    assert (article["year"], article["volume"], article["pages"]) == (2026, "12", "12-15")
    assert article["doi"] == "10.0000/jb.2026.09.012"
    assert article["doi_url"] == "https://doi.org/10.0000/jb.2026.09.012"
    assert article["url"] == "https://journal.example/articles/1"
    assert article["journal_name"] == "Journal Detail" and article["source_name"] == "Detail source"
    assert (article["source_type"], article["access_type"]) == ("journal", "subscription")
    assert article["discovered_at"].startswith("2026-11-26T07:00:00")


def test_fields_follow_the_form_and_hold_values_and_passage_numbers(world: dict) -> None:
    body = get(world)
    keys = [f["key"] for f in body["fields"]]
    assert keys[:3] == ["patient_age", "patient_sex", "active_substance"]  # the order of the form
    assert len(keys) == 16  # every active field of the schema, filled or not
    assert (field(body, "patient_age")["label"], field(body, "patient_age")["section"]) == (
        "Age",
        "Patient",
    )
    assert field(body, "patient_age")["value"] == "67 years"
    assert field(body, "patient_age")["passages"] == [1]
    assert field(body, "active_substance")["passages"] == [2]


def test_a_field_not_reported_is_empty_and_cites_nothing(world: dict) -> None:
    body = get(world)
    for key in ("patient_sex", "dose"):  # one stored without a value, one never stored
        assert field(body, key) == {
            "key": key,
            "label": field(body, key)["label"],
            "section": field(body, key)["section"],
            "value": None,
            "edited": False,
            "ai_value": None,
            "proposal": False,
            "passages": [],
        }


def test_passages_are_numbered_once_with_pages_and_the_fields_that_cite_them(world: dict) -> None:
    body = get(world)
    by_block = {p["block_index"]: p for p in body["passages"]}
    assert [p["number"] for p in body["passages"]] == [1, 2, 3, 4, 5][: len(body["passages"])]
    assert len(body["passages"]) == 4  # blocks 1, 2, 5, 6: block 2 is cited by three fields
    assert by_block[2]["pages"] == [3, 4] and by_block[2]["text"] == "took cardioxetan"
    assert sorted(by_block[2]["used_by"]) == [
        "active_substance",
        "meddra_preferred_term",
        "reported_term",
    ]
    assert by_block[5]["used_by"] == ["reported_term", "meddra_preferred_term"]  # form order
    assert (
        field(body, "reported_term")["passages"] == field(body, "meddra_preferred_term")["passages"]
    )


def test_the_meddra_term_is_marked_as_a_proposal_of_the_model(world: dict) -> None:
    body = get(world)
    assert field(body, "meddra_preferred_term")["proposal"] is True
    assert field(body, "reported_term")["proposal"] is False


def test_a_passage_of_an_html_source_has_no_pages(world: dict) -> None:
    put(world["db"], world["case"], "route", "oral", [block(9, "by mouth")])
    passage = next(p for p in get(world)["passages"] if p["block_index"] == 9)
    assert passage["pages"] == []


def test_the_operator_value_wins_and_the_model_value_is_kept_beside_it(world: dict) -> None:
    db, case = world["db"], world["case"]
    for key, operator in (("patient_age", "68 years"), ("active_substance", "cardioxetan")):
        field_id = db.scalar(select(CaseSchema.id).where(CaseSchema.field_key == key))
        db.get(CaseField, (case.id, field_id)).operator_value = operator
    db.flush()
    body = get(world)
    age = field(body, "patient_age")
    assert (age["value"], age["edited"], age["ai_value"]) == ("68 years", True, "67 years")
    same = field(body, "active_substance")  # the operator confirmed the same value
    assert (same["value"], same["edited"], same["ai_value"]) == ("cardioxetan", False, None)


def test_a_value_that_is_not_text_is_shown_as_json_text(world: dict) -> None:
    put(world["db"], world["case"], "dose", {"amount": 20, "unit": "mg"}, [block(7, "20 mg", 3)])
    assert json.loads(field(get(world), "dose")["value"]) == {"amount": 20, "unit": "mg"}


def test_the_seriousness_comes_from_its_field_then_from_the_column(world: dict) -> None:
    db, case = world["db"], world["case"]
    field_id = db.scalar(select(CaseSchema.id).where(CaseSchema.field_key == "seriousness"))
    db.get(CaseField, (case.id, field_id)).operator_value = "not_serious"
    db.flush()
    assert get(world)["case"]["seriousness"] == "not_serious"
    db.get(CaseField, (case.id, field_id)).operator_value = "whatever"  # not a closed value
    db.get(CaseField, (case.id, field_id)).ai_value = None
    db.flush()
    assert get(world)["case"]["seriousness"] == "fatal_life_threatening"  # the copy in the column
    case.seriousness = None
    db.flush()
    assert get(world)["case"]["seriousness"] is None  # not stated


def test_a_field_switched_off_is_not_shown(world: dict) -> None:
    db = world["db"]
    row = db.scalars(select(CaseSchema).where(CaseSchema.field_key == "patient_age")).one()
    row.definition = row.definition | {"active": False}
    db.flush()
    body = get(world)
    assert "patient_age" not in [f["key"] for f in body["fields"]]
    assert all(1 not in f["passages"] or f["key"] != "patient_age" for f in body["fields"])


def test_malformed_stored_passages_are_skipped(world: dict) -> None:
    put(world["db"], world["case"], "route", "oral", [{"block_index": "x"}, "text", {"text": 1}])
    assert field(get(world), "route")["passages"] == []


def test_the_screening_is_the_latest_result_or_none(world: dict) -> None:
    db, article = world["db"], world["article"]
    assert get(world)["screening"] is None
    now = datetime.now(UTC)
    for minutes, reason in ((0, "first reason"), (5, "second reason")):
        db.add(
            ScreeningResult(
                article_id=article.id,
                decision="relevant",
                reason=reason,
                criteria_version="v1#abc",
                prompt_version="screening/v1",
                model="test-model",
                created_at=now + timedelta(minutes=minutes),
            )
        )
    db.flush()
    screening = get(world)["screening"]
    assert screening["reason"] == "second reason"
    assert (screening["criteria_version"], screening["prompt_version"], screening["model"]) == (
        "v1#abc",
        "screening/v1",
        "test-model",
    )


def test_missing_article_data_is_null_and_unsafe_addresses_are_dropped(world: dict) -> None:
    article = world["article"]
    article.journal_id = article.authors = article.publication_year = None
    article.volume = article.pages = None
    article.doi, article.url = "not a doi", "javascript:alert(1)"
    world["db"].flush()
    body = get(world)["article"]
    assert body["journal_name"] is None and body["authors"] == [] and body["year"] is None
    assert body["volume"] is None and body["pages"] is None
    assert (body["doi"], body["doi_url"], body["url"]) == ("not a doi", None, None)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://a.example/x", "https://a.example/x"),
        ("  HTTP://a.example  ", "HTTP://a.example"),
        ("javascript:alert(1)", None),
        ("data:text/html,x", None),
        ("//a.example", None),
        ("https://a.example/a b", None),
        ("https://a.example/\n", "https://a.example/"),
        ("https://a.example/\x07", None),
        ("https://a.example/" + "x" * 2000, None),
        ("", None),
        (None, None),
    ],
)
def test_only_http_addresses_become_links(value: str | None, expected: str | None) -> None:
    assert safe_url(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("10.1000/abc", ("10.1000/abc", "https://doi.org/10.1000/abc")),
        ("http://dx.doi.org/10.1000/abc", ("10.1000/abc", "https://doi.org/10.1000/abc")),
        ("10.1000/a b", ("10.1000/a b", None)),
        ("10.1000/a?b#c", ("10.1000/a?b#c", "https://doi.org/10.1000/a%3Fb%23c")),
        ("abc", ("abc", None)),
        ("  ", (None, None)),
        (None, (None, None)),
    ],
)
def test_a_doi_links_only_when_it_starts_with_10(value: str | None, expected: tuple) -> None:
    assert doi_of(value) == expected


def test_a_duplicate_and_the_excluded_states(world: dict) -> None:
    case = world["case"]
    case.type = "possible_duplicate"
    case.status = "excluded_rejected"
    case.rejection_reason = "Not related to a monitored product"
    world["db"].flush()
    assert client().get(f"/cases/{case.id}").status_code == 404
    case.status = "excluded_duplicate"
    world["db"].flush()
    response = client().get(f"/cases/{case.id}")
    assert response.status_code == 404


def test_reading_writes_no_audit_event_and_does_not_ask_once_per_field(world: dict) -> None:
    db = world["db"]
    http = client()  # signing in is audited, reading is not
    before = db.scalar(select(func.count()).select_from(AuditEvent))
    statements: list[str] = []
    engine = db.get_bind()

    def count(conn, cursor, statement, *args):  # noqa: ANN001, ANN002, ANN202
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        assert http.get(f"/cases/{world['case'].id}").status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert db.scalar(select(func.count()).select_from(AuditEvent)) == before
    # Four to read the case and one for the active priority rules (ADR 0027): none per field.
    assert len([s for s in statements if s.lstrip().upper().startswith("SELECT")]) <= 5
