import os
from collections.abc import Iterator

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
