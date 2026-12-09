"""Settings endpoints: roles, validation, audit events. Fictional data only; the scraper is
replaced by a fake. The database tests are rolled back."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from app import auth, product_routes, scraper_client, settings_routes, source_routes
from app.main import app
from app.models import AppSetting, AuditEvent
from app.product_routes import ProductInput
from app.search_runs import FREQUENCY_KEY
from app.source_routes import SourceInput

PASSPHRASE = "test-passphrase"
URL = "https://journal.example.test/archive"
ENDPOINTS = [
    ("get", "/sources"),
    ("get", "/sources/adapters"),
    ("post", "/sources"),
    ("put", "/sources/1"),
    ("get", "/products"),
    ("post", "/products"),
    ("put", "/products/1"),
    ("delete", "/products/1"),
    ("get", "/settings/search"),
    ("put", "/settings/search"),
]


def source_body(**changes: object) -> dict:
    body = {
        "name": f"Test source {uuid4()}",
        "url": URL,
        "source_type": "journal",
        "access_type": "open_access",
        "adapter": "fake",
        "active": False,
    }
    return body | changes


@pytest.fixture(autouse=True)
def secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSPHRASE", PASSPHRASE)
    monkeypatch.setenv("JWT_SECRET", "x" * 32)


@pytest.fixture
def db(engines: tuple[Engine, Engine], monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    with engines[1].connect() as connection:
        transaction = connection.begin()

        @contextmanager
        def rolled_back_session() -> Iterator[Session]:
            with Session(connection, join_transaction_mode="create_savepoint") as session:
                yield session

        for module in (auth, source_routes, product_routes, settings_routes):
            monkeypatch.setattr(module, "get_session", rolled_back_session)
        with rolled_back_session() as session:
            yield session
        transaction.rollback()


@pytest.fixture
def scraper(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The adapters the fake scraper offers."""
    adapters = ["fake"]
    monkeypatch.setattr(scraper_client, "list_adapters", lambda: adapters)
    return adapters


def broken_scraper() -> list[str]:
    raise scraper_client.ScraperUnavailable


def client(role: str) -> TestClient:
    http = TestClient(app)
    body = {"passphrase": PASSPHRASE, "role": role}
    assert http.post("/auth/login", json=body).status_code == 200
    return http


def events(db: Session, entity_type: str, entity_id: object) -> list[AuditEvent]:
    rows = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_type == entity_type, AuditEvent.entity_id == str(entity_id))
        .order_by(AuditEvent.id)
    )
    return list(rows)


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
def test_settings_need_a_session(db: Session, method: str, path: str) -> None:
    assert TestClient(app).request(method, path, json={}).status_code == 401


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
def test_settings_are_for_super_admins(db: Session, method: str, path: str) -> None:
    assert client("user").request(method, path, json={}).status_code == 403


@pytest.mark.parametrize(
    "changes",
    [
        {"name": "   "},
        {"name": "x" * 201},
        {"url": "ftp://journal.example.test"},
        {"url": "journal.example.test"},
        {"url": "https:journal.example.test"},
        {"url": "https://user:secret@journal.example.test"},
        {"url": "https://journal.example.test/a b"},
        {"source_type": "blog"},
        {"access_type": "free"},
        {"adapter": " "},
        {"last_check_result": "ok"},
    ],
)
def test_invalid_source_is_rejected(changes: dict) -> None:
    with pytest.raises(ValidationError):
        SourceInput.model_validate(source_body(**changes))


@pytest.mark.parametrize(
    "kind", ["journal", "bulletin", "press_release", "news", "congress_proceedings"]
)
def test_every_source_type_is_accepted(kind: str) -> None:
    assert SourceInput.model_validate(source_body(source_type=kind)).source_type == kind


def test_names_are_cleaned_and_deduplicated() -> None:
    product = ProductInput(
        active_ingredient="  Testium   alpha ", brand_names=["Brand", "brand ", "Other"]
    )
    assert product.active_ingredient == "Testium alpha"
    assert product.brand_names == ["Brand", "Other"]
    with pytest.raises(ValidationError):
        ProductInput(active_ingredient="Testium", synonyms=[""])


def test_source_changes_are_recorded(db: Session, scraper: list[str]) -> None:
    admin = client("superadmin")
    body = source_body()
    created = admin.post("/sources", json=body)
    assert created.status_code == 201
    source_id = created.json()["id"]
    assert created.json()["last_checked_at"] is None

    assert admin.put(f"/sources/{source_id}", json=body).status_code == 200  # nothing changed
    updated = admin.put(f"/sources/{source_id}", json=body | {"active": True})
    assert updated.status_code == 200 and updated.json()["active"]

    log = events(db, "source", source_id)
    assert [event.action for event in log] == ["source.created", "source.updated"]
    assert log[1].actor_role == "superadmin"
    assert log[1].old_value["active"] is False and log[1].new_value["active"] is True
    assert source_id in [row["id"] for row in admin.get("/sources").json()]
    assert admin.put("/sources/0", json=body).status_code == 404


def test_duplicate_source_name_ignores_case_and_spaces(db: Session) -> None:
    admin = client("superadmin")
    name = f"Test journal {uuid4()}"
    assert admin.post("/sources", json=source_body(name=name)).status_code == 201
    other = admin.post("/sources", json=source_body()).json()
    again = source_body(name=f"  {name.upper().replace(' ', '   ')} ")
    assert admin.post("/sources", json=again).status_code == 409
    assert admin.put(f"/sources/{other['id']}", json=again).status_code == 409
    assert [event.action for event in events(db, "source", other["id"])] == ["source.created"]


@pytest.mark.parametrize(
    "changes",
    [{"url": None}, {"adapter": None}, {"access_type": "subscription"}, {"adapter": "unknown"}],
)
def test_source_that_cannot_be_crawled_is_not_activated(
    db: Session, scraper: list[str], changes: dict
) -> None:
    admin = client("superadmin")
    assert admin.post("/sources", json=source_body(active=True, **changes)).status_code == 422
    assert admin.post("/sources", json=source_body(**changes)).status_code == 201


def test_unreachable_scraper_blocks_activation_only(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scraper_client, "list_adapters", broken_scraper)
    admin = client("superadmin")
    assert admin.get("/sources/adapters").status_code == 503
    body = source_body()
    source_id = admin.post("/sources", json=body).json()["id"]
    refused = admin.put(f"/sources/{source_id}", json=body | {"active": True})
    assert refused.status_code == 503 and "scraper" in refused.json()["detail"]

    monkeypatch.setattr(scraper_client, "list_adapters", lambda: ["fake"])
    assert admin.put(f"/sources/{source_id}", json=body | {"active": True}).status_code == 200
    monkeypatch.setattr(scraper_client, "list_adapters", broken_scraper)
    renamed = body | {"active": True, "name": f"Renamed {uuid4()}"}
    assert admin.put(f"/sources/{source_id}", json=renamed).status_code == 200


@pytest.mark.parametrize("answer", [httpx.ConnectError("down"), {"not": "a list"}, 500])
def test_scraper_client_reports_failures(monkeypatch: pytest.MonkeyPatch, answer: object) -> None:
    def get(url: str, timeout: float) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        status = answer if isinstance(answer, int) else 200
        return httpx.Response(status, json=answer, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    with pytest.raises(scraper_client.ScraperUnavailable):
        scraper_client.list_adapters()


def test_product_life_cycle_is_recorded(db: Session) -> None:
    admin = client("superadmin")
    name = f"Testium {uuid4()}"
    body = {"active_ingredient": name, "brand_names": ["Fictibrand"], "synonyms": []}
    created = admin.post("/products", json=body)
    assert created.status_code == 201
    product_id = created.json()["id"]
    duplicate = {"active_ingredient": f" {name.upper()} "}
    assert admin.post("/products", json=duplicate).status_code == 409

    assert admin.put(f"/products/{product_id}", json=body).status_code == 200  # nothing changed
    changed = body | {"synonyms": ["Fictisyn"]}
    assert admin.put(f"/products/{product_id}", json=changed).status_code == 200
    assert admin.delete(f"/products/{product_id}").status_code == 204
    assert admin.delete(f"/products/{product_id}").status_code == 404

    log = events(db, "product", product_id)
    assert [event.action for event in log] == [
        "product.created",
        "product.updated",
        "product.deleted",
    ]
    assert log[2].old_value == changed
    assert product_id not in [row["id"] for row in admin.get("/products").json()]


def test_search_frequency_records_the_effective_old_value(db: Session) -> None:
    db.execute(delete(AppSetting).where(AppSetting.key == FREQUENCY_KEY))
    db.commit()
    before = len(events(db, "settings", FREQUENCY_KEY))
    admin = client("superadmin")
    path = "/settings/search"
    assert admin.get(path).json() == {"search_frequency_days": 7}
    assert admin.put(path, json={"search_frequency_days": 7}).status_code == 200  # no change
    assert admin.put(path, json={"search_frequency_days": 14}).status_code == 200
    assert admin.put(path, json={"search_frequency_days": 1}).status_code == 200
    for wrong in (0, 366, 1.5, "7", True):
        assert admin.put(path, json={"search_frequency_days": wrong}).status_code == 422

    log = events(db, "settings", FREQUENCY_KEY)[before:]
    assert [(e.old_value[FREQUENCY_KEY], e.new_value[FREQUENCY_KEY]) for e in log] == [
        (7, 14),
        (14, 1),
    ]
    assert admin.get(path).json() == {"search_frequency_days": 1}
