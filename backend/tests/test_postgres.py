import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import ProgrammingError

from app.config import Settings
from app.main import app


def test_migrations_and_health_with_application_role(monkeypatch: pytest.MonkeyPatch) -> None:
    owner_user = os.getenv("TEST_DB_OWNER_USER")
    owner_password = os.getenv("TEST_DB_OWNER_PASSWORD")
    if not owner_user or not owner_password:
        pytest.skip("Set TEST_DB_OWNER_USER and TEST_DB_OWNER_PASSWORD for PostgreSQL integration")

    app_settings = Settings()
    migration_config = Config("alembic.ini")
    with monkeypatch.context() as owner_env:
        owner_env.setenv("DB_USER", owner_user)
        owner_env.setenv("DB_PASSWORD", owner_password)
        command.upgrade(migration_config, "head")

    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

    engine = create_engine(app_settings.database_url)
    try:
        assert {
            "sources",
            "products",
            "search_runs",
            "articles",
            "case_schema",
            "cases",
            "case_fields",
            "app_settings",
        } <= set(inspect(engine).get_table_names())

        with engine.connect() as connection:
            assert connection.scalar(text("SELECT current_user")) == app_settings.db_user
            test_key = {"key": f"t04_test_{uuid4()}"}
            connection.execute(
                text("INSERT INTO app_settings (key, value) VALUES (:key, 'true')"), test_key
            )
            assert (
                connection.scalar(text("SELECT value FROM app_settings WHERE key = :key"), test_key)
                is True
            )

        for statement in (
            "CREATE TABLE t04_forbidden (id integer)",
            "ALTER TABLE sources ADD COLUMN t04_forbidden integer",
            "DELETE FROM alembic_version",
        ):
            with engine.connect() as connection, pytest.raises(ProgrammingError) as error:
                connection.execute(text(statement))
            assert error.value.orig.sqlstate == "42501"
    finally:
        engine.dispose()
