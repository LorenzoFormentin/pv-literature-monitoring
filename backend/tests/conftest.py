import os
from collections.abc import Iterator
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine

from app.config import Settings
from app.models import Notification, NotificationCaseState, NotificationDelivery, NotificationWork


@pytest.fixture
def drop_notification_schema():
    """Rewind test-only DDL before exercising an older migration in a rollback transaction."""

    def drop(connection: Connection) -> None:
        assert connection.in_transaction()
        for model in (NotificationDelivery, NotificationWork, NotificationCaseState, Notification):
            model.__table__.drop(connection)

    return drop


@pytest.fixture(scope="session")
def engines() -> Iterator[tuple[Engine, Engine]]:
    """(owner, application) engines on a migrated database."""
    owner_user = os.getenv("TEST_DB_OWNER_USER")
    owner_password = os.getenv("TEST_DB_OWNER_PASSWORD")
    if not owner_user or not owner_password:
        pytest.skip("Set TEST_DB_OWNER_USER and TEST_DB_OWNER_PASSWORD for PostgreSQL integration")

    app_url = Settings().database_url
    with pytest.MonkeyPatch.context() as owner_env:
        owner_env.setenv("DB_USER", owner_user)
        owner_env.setenv("DB_PASSWORD", owner_password)
        command.upgrade(Config("alembic.ini"), "head")
        owner = create_engine(Settings().database_url)
    application = create_engine(app_url)
    yield owner, application
    owner.dispose()
    application.dispose()


@pytest.fixture(scope="session")
def activity_engines(engines: tuple[Engine, Engine]) -> Iterator[tuple[Engine, Engine]]:
    """Keep committed T26 concurrency fixtures out of other PostgreSQL integration tests."""
    yield from isolated_database(engines, "t26")


@pytest.fixture
def support_engines(engines: tuple[Engine, Engine]) -> Iterator[tuple[Engine, Engine]]:
    """Keep committed support work out of existing audit and concurrency fixtures."""
    yield from isolated_database(engines, "t27")


def isolated_database(
    engines: tuple[Engine, Engine],
    prefix: str,
) -> Iterator[tuple[Engine, Engine]]:
    owner, application = engines
    app_user = application.url.username
    assert app_user
    database = f"{prefix}_test_{uuid4().hex}"
    quote = owner.dialect.identifier_preparer.quote_identifier
    db_name, app_role = quote(database), quote(app_user)
    maintenance = owner.execution_options(isolation_level="AUTOCOMMIT")
    with maintenance.connect() as conn:
        conn.exec_driver_sql(f"CREATE DATABASE {db_name} TEMPLATE template0")
    isolated_owner = create_engine(owner.url.set(database=database))
    isolated_app = create_engine(application.url.set(database=database))
    try:
        with isolated_owner.begin() as conn:
            conn.exec_driver_sql(f"GRANT CONNECT ON DATABASE {db_name} TO {app_role}")
            conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {app_role}")
            conn.exec_driver_sql(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {app_role}"
            )
            conn.exec_driver_sql(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                f"GRANT USAGE, SELECT ON SEQUENCES TO {app_role}"
            )
        with pytest.MonkeyPatch.context() as environment:
            environment.setenv("DB_NAME", database)
            environment.setenv("DB_USER", str(owner.url.username))
            environment.setenv("DB_PASSWORD", str(owner.url.password))
            command.upgrade(Config("alembic.ini"), "head")
        yield isolated_owner, isolated_app
    finally:
        isolated_app.dispose()
        isolated_owner.dispose()
        with maintenance.connect() as conn:
            conn.exec_driver_sql(f"DROP DATABASE {db_name}")
