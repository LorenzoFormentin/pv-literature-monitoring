from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated
from unittest.mock import MagicMock

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app import auth
from app.audit import Event
from app.main import app

PASSPHRASE = "test-passphrase"
SECRET = "test-secret-" + "x" * 32


@pytest.fixture
def events(monkeypatch: pytest.MonkeyPatch) -> list[Event]:
    """Configured authentication with the database replaced by a list of recorded events."""
    for name, value in {
        "DB_NAME": "unused",
        "DB_USER": "unused",
        "DB_PASSWORD": "unused",
        "DEMO_PASSPHRASE": PASSPHRASE,
        "JWT_SECRET": SECRET,
    }.items():
        monkeypatch.setenv(name, value)
    recorded: list[Event] = []

    @contextmanager
    def no_database() -> Iterator[MagicMock]:
        yield MagicMock()

    monkeypatch.setattr(auth, "get_session", no_database)
    monkeypatch.setattr(auth, "record_event", lambda _db, event: recorded.append(event))
    return recorded


def login(client: TestClient, role: str = "user", passphrase: str = PASSPHRASE):
    return client.post("/auth/login", json={"passphrase": passphrase, "role": role})


@pytest.mark.parametrize("role", ["user", "superadmin"])
def test_sign_in_and_out(events: list[Event], role: str) -> None:
    client = TestClient(app)
    response = login(client, role)
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "max-age=28800" in cookie
    assert client.get("/auth/me").json() == {"role": role}

    assert client.post("/auth/logout").status_code == 204
    assert client.get("/auth/me").status_code == 401
    assert [(e.action, e.actor_role) for e in events] == [
        ("session.signed_in", role),
        ("session.signed_out", role),
    ]
    assert events[0].entity_id == events[1].entity_id


def test_wrong_passphrase_or_role(events: list[Event]) -> None:
    client = TestClient(app)
    assert login(client, passphrase="wrong").status_code == 401
    assert login(client, passphrase="wròng").status_code == 401
    assert login(client, role="root").status_code == 422
    assert "set-cookie" not in login(client, passphrase="wrong").headers
    assert events == []


def token(secret: str = SECRET, **claims) -> str:
    payload = {"role": "superadmin", "jti": "1", "exp": datetime.now(UTC) + timedelta(hours=1)}
    return jwt.encode(payload | claims, secret, algorithm="HS256")


@pytest.mark.parametrize(
    "cookie",
    [
        None,
        "garbage",
        token(secret="another-secret-" + "y" * 32),
        token(exp=datetime.now(UTC) - timedelta(seconds=1)),
        token(role="root"),
    ],
)
def test_missing_forged_or_expired_cookie(events: list[Event], cookie: str | None) -> None:
    client = TestClient(app, cookies={auth.COOKIE: cookie} if cookie else None)
    assert client.get("/auth/me").status_code == 401
    assert client.post("/auth/logout").status_code == 204
    assert events == []


def test_superadmin_only(events: list[Event]) -> None:
    protected = FastAPI()

    @protected.get("/admin")
    def admin(session: Annotated[auth.SessionInfo, Depends(auth.require_superadmin)]) -> None:
        return None

    for role, expected in (("user", 403), ("superadmin", 200)):
        client = TestClient(protected, cookies={auth.COOKIE: token(role=role)})
        assert client.get("/admin").status_code == expected


@pytest.mark.parametrize(("variable", "value"), [("DEMO_PASSPHRASE", ""), ("JWT_SECRET", "short")])
def test_closed_when_not_configured(
    events: list[Event], monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    monkeypatch.setenv(variable, value)
    assert login(TestClient(app)).status_code == 503
    assert events == []
