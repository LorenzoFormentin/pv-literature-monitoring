"""PostgreSQL integration: migrations, models, role permissions and the audit trail.

Everything written here is rolled back, so no event stays in the append-only table.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app import auth
from app.audit import Event, record_event
from app.config import Settings
from app.main import app
from app.models import Article, AuditEvent, Base, Case, Journal, SearchRun, Source


@pytest.fixture(scope="module")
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


@pytest.fixture
def session(engines: tuple[Engine, Engine]) -> Iterator[Session]:
    with Session(engines[1]) as session:
        yield session
        session.rollback()


def new_case(session: Session) -> Case:
    source = Source(name=f"test {uuid4()}")
    journal = Journal(name=f"Journal {uuid4()}")
    session.add_all([source, journal])
    session.flush()
    article = Article(
        source_id=source.id,
        journal_id=journal.id,
        title="t",
        discovered_at=datetime.now(UTC),
        status="test",
    )
    session.add(article)
    session.flush()
    case = Case(article_id=article.id, type="possible_adverse_case", day_zero=date.today())
    session.add(case)
    session.flush()
    return case


def approval(case: Case) -> Event:
    return Event(
        actor_type="user",
        actor_role="user",
        action="case.approved",
        case_id=case.id,
        article_id=case.article_id,
        old_value={"status": "to_be_reviewed"},
        new_value={"status": "approved"},
        reason="Confirmed",
    )


def sqlstate(session: Session, statement: str) -> str:
    with pytest.raises(DBAPIError) as error, session.begin_nested():
        session.execute(text(statement))
    return error.value.orig.sqlstate


def test_health_with_application_role(engines: tuple[Engine, Engine]) -> None:
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_models_match_migrations(engines: tuple[Engine, Engine]) -> None:
    with engines[0].connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_application_role_cannot_change_the_schema(session: Session) -> None:
    assert session.scalar(text("SELECT current_user")) == Settings().db_user
    for statement in (
        "CREATE TABLE forbidden (id integer)",
        "ALTER TABLE sources ADD COLUMN forbidden integer",
        "DELETE FROM alembic_version",
    ):
        assert sqlstate(session, statement) == "42501"


@pytest.mark.parametrize("reason", ["", "   ", "\n\t"])
def test_rejection_needs_a_non_blank_reason(session: Session, reason: str) -> None:
    case = new_case(session)
    case.status, case.rejection_reason = "excluded_rejected", reason
    with pytest.raises(IntegrityError, match="ck_cases_rejection_reason"):
        session.flush()


def test_journal_name_is_unique_ignoring_case_and_spaces(session: Session) -> None:
    session.add(Journal(name="Test  Journal of X"))
    session.flush()
    session.add(Journal(name=" test journal OF x "))
    with pytest.raises(IntegrityError, match="uq_journals_name"):
        session.flush()


def test_record_event_and_application_role_is_insert_only(session: Session) -> None:
    case = new_case(session)
    row = record_event(session, approval(case))
    stored = session.execute(
        select(
            AuditEvent.entity_type, AuditEvent.entity_id, AuditEvent.agent_details.is_(None)
        ).where(AuditEvent.id == row.id)
    ).one()
    assert stored == ("case", str(case.id), True)
    for statement in (
        "UPDATE audit_events SET reason = 'x'",
        "DELETE FROM audit_events",
        "TRUNCATE audit_events",
    ):
        assert sqlstate(session, statement) == "42501"


def test_triggers_stop_the_owner_too(engines: tuple[Engine, Engine]) -> None:
    with Session(engines[0]) as session:
        record_event(session, approval(new_case(session)))
        for statement in (
            "UPDATE audit_events SET reason = 'x'",
            "DELETE FROM audit_events",
            "TRUNCATE audit_events",
            "TRUNCATE cases CASCADE",
        ):
            assert sqlstate(session, statement) == "23001"
        session.rollback()


def test_database_sets_the_timestamp(session: Session) -> None:
    run = SearchRun(trigger="manual")
    session.add(run)
    session.flush()
    year = session.scalar(
        text(
            "INSERT INTO audit_events (occurred_at, actor_type, action, entity_type, entity_id) "
            "VALUES ('2000-01-01', 'system', 'search_run.started', 'search_run', :id) "
            "RETURNING extract(year FROM occurred_at)"
        ),
        {"id": str(run.id)},
    )
    assert year > 2000


def test_case_event_must_name_the_article_of_the_case(session: Session) -> None:
    first, second = new_case(session), new_case(session)
    event = approval(first).model_copy(update={"article_id": second.article_id})
    with pytest.raises(IntegrityError, match="fk_audit_events_case_article"):
        record_event(session, event)


def test_rollback_removes_change_and_event_together(engines: tuple[Engine, Engine]) -> None:
    with Session(engines[1]) as session:
        count = select(func.count()).select_from(AuditEvent)
        before = session.scalar(count)
        case = new_case(session)
        case_id = case.id
        record_event(session, approval(case))
        session.rollback()
        assert session.scalar(count) == before
        assert session.get(Case, case_id) is None


def test_sign_in_is_stored_in_the_audit_trail(
    engines: tuple[Engine, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEMO_PASSPHRASE", "test-passphrase")
    monkeypatch.setenv("JWT_SECRET", "x" * 32)
    with engines[1].connect() as connection, connection.begin() as transaction:

        @contextmanager
        def rolled_back_session() -> Iterator[Session]:
            with Session(connection, join_transaction_mode="create_savepoint") as session:
                yield session

        monkeypatch.setattr(auth, "get_session", rolled_back_session)
        response = TestClient(app).post(
            "/auth/login", json={"passphrase": "test-passphrase", "role": "superadmin"}
        )
        assert response.status_code == 200
        stored = connection.execute(
            select(AuditEvent.actor_role, AuditEvent.entity_type)
            .where(AuditEvent.action == "session.signed_in")
            .order_by(AuditEvent.id.desc())
        ).first()
        assert tuple(stored) == ("superadmin", "session")
        transaction.rollback()
