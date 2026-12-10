"""T33: the demo data script on a new database, with the API, without network (ADR 0033)."""

import json
from collections import Counter
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import db as app_db
from app.case_reports import process_report
from app.db import get_session
from app.main import app
from app.models import AuditEvent, Case, CaseDuplicateCandidate, SearchRun
from app.notification_work import baseline_batch, consume_one
from app.qdrant_client import QdrantClient
from demo.load import Refused, check_ready, load, main
from tests.conftest import isolated_database

DIMENSIONS = 256


def memory_qdrant() -> QdrantClient:
    """Enough of Qdrant for the indexing writes, in memory."""
    collections: dict[str, dict] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        _, _, collection, *route = request.url.path.split("/")
        if route:
            return httpx.Response(200, json={"status": "ok", "result": {"status": "completed"}})
        if request.method == "PUT":
            collections[collection] = json.loads(request.content)["vectors"]
            return httpx.Response(200, json={"status": "ok", "result": True})
        if collection not in collections:
            return httpx.Response(404)
        vectors = collections[collection]
        return httpx.Response(200, json={"result": {"config": {"params": {"vectors": vectors}}}})

    return QdrantClient("http://qdrant.test", DIMENSIONS, transport=httpx.MockTransport(handle))


@pytest.fixture
def stack(engines, monkeypatch, tmp_path):
    for _, application in isolated_database(engines, "t33"):
        monkeypatch.setenv("DB_NAME", str(application.url.database))
        monkeypatch.setenv("DEMO_PASSPHRASE", "demo-test")
        monkeypatch.setenv("JWT_SECRET", "x" * 32)
        monkeypatch.setenv("SYNTHETIC_CLINICAL_APPROVAL_ENABLED", "true")
        monkeypatch.setenv("STORAGE_PATH", str(tmp_path))
        app_db.session_factory.cache_clear()
        try:
            yield tmp_path
        finally:
            app_db.session_factory().kw["bind"].dispose()
            app_db.session_factory.cache_clear()


def signed_in(role: str) -> TestClient:
    client = TestClient(app)
    response = client.post("/auth/login", json={"passphrase": "demo-test", "role": role})
    assert response.status_code == 200
    return client


def prepare(admin: TestClient) -> None:
    """What seed.sh and the notification activation do before the script."""
    for name in ("amiodarone", "sotalol", "prednisone"):
        body = {"active_ingredient": name, "brand_names": [], "synonyms": []}
        assert admin.post("/products", json=body).status_code == 201
    done = False
    while not done:
        with get_session() as db:
            done = baseline_batch(db)
            db.commit()


def similarity_state(row: dict) -> str:
    if row["level"] == "article":
        return "—"
    if row["case_fields_compared"] is None:
        return "Not computed"
    if row["case_fields_compared"] == 0:
        return "No fields to compare"
    return "value"


def test_the_demo_fills_every_screen_once(stack: Path) -> None:
    admin, user = signed_in("superadmin"), signed_in("user")
    prepare(admin)

    done = load(get_session, user, admin, stack, memory_qdrant(), DIMENSIONS)

    assert done == {"articles": 10, "cases": 8, "approved": True}
    # The lists show what T23 lets the operator review: a case blocked by an open pair is in the
    # Duplicates list, and an excluded case only in the Activity log and its own page.
    with get_session() as db:
        stored = Counter(db.scalars(select(Case.status)))
        similarity = dict(
            db.execute(
                select(CaseDuplicateCandidate.id, CaseDuplicateCandidate.field_similarity)
            ).all()
        )
    assert stored == {"to_be_reviewed": 4, "in_progress": 2, "approved": 1, "excluded_rejected": 1}
    counts = user.get("/cases/status-counts").json()["counts"]
    assert counts == {
        "to_be_reviewed": 2,
        "in_progress": 1,
        "approved": 1,
        "excluded_rejected": 0,
        "excluded_duplicate": 0,
    }
    events = user.get("/cases", params={"page_size": 100}).json()["items"]
    assert {item["priority"] for item in events if item["status"] != "approved"} == {
        "high",
        "medium",
        "low",
    }

    dashboard = user.get("/dashboard").json()
    assert (dashboard["to_be_reviewed"], dashboard["in_progress"]) == (2, 1)
    assert dashboard["approved_this_week"] == 1
    assert dashboard["duplicates"]["pending"] == 4
    assert dashboard["last_search"]["outcome"] == "succeeded"
    assert dashboard["last_search"]["new_articles"] == 3

    rows = user.get("/duplicates", params={"page_size": 100}).json()["items"]
    assert Counter(similarity_state(row) for row in rows) == {
        "—": 1,
        "value": 1,
        "No fields to compare": 1,
        "Not computed": 1,
    }
    [pending] = [row for row in rows if similarity_state(row) == "value"]
    assert pending["case_field_similarity"] > 0.9  # the same patient, in two languages
    [decided] = set(similarity) - {row["id"] for row in rows if row["level"] == "case"}
    assert similarity[decided] < 0.5  # different patients, dismissed by the operator

    # The approved case gets its Word report, and the notifications are published.
    assert process_report(stack)
    assert list(stack.rglob("*.docx"))
    while True:
        with get_session() as db:
            if not consume_one(db):
                break
            db.commit()
    assert user.get("/notifications").json()["items"]
    activity = user.get("/activity-log")
    assert activity.status_code == 200, activity.text
    assert activity.json()["items"]

    with get_session() as db:
        events_before = db.scalar(select(func.count()).select_from(AuditEvent))
    assert load(get_session, user, admin, stack, memory_qdrant(), DIMENSIONS) is None
    with get_session() as db:
        assert db.scalar(select(func.count()).select_from(AuditEvent)) == events_before


def test_the_demo_refuses_a_database_with_searches(engines) -> None:
    with engines[1].connect() as connection, connection.begin() as transaction:
        from sqlalchemy.orm import Session

        with Session(connection, join_transaction_mode="create_savepoint") as db:
            db.add(SearchRun(trigger="manual"))
            db.flush()
            with pytest.raises(Refused, match="already holds"):
                check_ready(db)
        transaction.rollback()


def test_the_demo_needs_the_confirmation_and_no_azure_key(monkeypatch, capsys) -> None:
    assert main([]) == 1
    assert "--confirm-demo-stack" in capsys.readouterr().err
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "not-a-real-key")
    assert main(["--confirm-demo-stack"]) == 1
    assert "Azure key" in capsys.readouterr().err
