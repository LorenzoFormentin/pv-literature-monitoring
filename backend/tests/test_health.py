from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.main import app


def test_health_returns_unavailable_when_database_connection_fails() -> None:
    with patch("app.main.get_session", side_effect=OperationalError(None, None, Exception())):
        response = TestClient(app).get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
