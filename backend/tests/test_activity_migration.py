import os
from importlib import import_module
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from fastapi import HTTPException
from sqlalchemy import create_engine, func, text
from sqlalchemy.orm import Session

from app.activity_export_requests import ExportScope, submit
from app.audit import Event, record_event
from app.clinical_decisions import Approval, approve_case
from app.config import Settings
from app.models import DuplicateCandidate, DuplicateDecision, Notification, NotificationDelivery
from tests.test_postgres import new_case


def test_populated_0016_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    database = os.getenv("TEST_ACTIVITY_UPGRADE_DB")
    if not database:
        pytest.skip("Set TEST_ACTIVITY_UPGRADE_DB to a dedicated synthetic PostgreSQL database")
    owner_user = os.environ["TEST_DB_OWNER_USER"]
    owner_password = os.environ["TEST_DB_OWNER_PASSWORD"]
    assert database != Settings().db_name
    monkeypatch.setenv("DB_NAME", database)
    application = create_engine(Settings().database_url)
    with monkeypatch.context() as owner_env:
        owner_env.setenv("DB_USER", owner_user)
        owner_env.setenv("DB_PASSWORD", owner_password)
        owner = create_engine(Settings().database_url)
        config = Config("alembic.ini")
        with owner.connect() as conn:
            revision = MigrationContext.configure(conn).get_current_revision()
        if revision == "0017":
            command.downgrade(config, "0016")
        else:
            command.upgrade(config, "0016")
        try:
            with Session(application) as db:
                first, second = new_case(db), new_case(db)
                first.synthetic_fixture = True
                pair = DuplicateCandidate(
                    article_low_id=first.article_id,
                    article_high_id=second.article_id,
                    origin_article_id=second.article_id,
                    evidence={"sample": True},
                )
                db.add(pair)
                db.flush()
                db.add(
                    DuplicateDecision(
                        article_candidate_id=pair.id,
                        cycle=1,
                        outcome="dismissed",
                        justification="Synthetic",
                        actor_role="user",
                        provenance="test",
                        idempotency_key=uuid4().hex,
                        request_hash="synthetic",
                        review_version="duplicate-review-v2",
                        manifest={},
                        rule_version="synthetic",
                    )
                )
                record_event(
                    db,
                    Event(
                        actor_type="user",
                        actor_role="user",
                        action="duplicate.decided",
                        entity_id=f"article:{pair.id}",
                        new_value={"outcome": "dismissed"},
                    ),
                )
                review_settings = Settings(
                    synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32
                )
                key = uuid4().hex
                approval = Approval(
                    expected_version=0, justification="Synthetic review", attested=True
                )
                with pytest.raises(HTTPException) as attestation, db.begin_nested():
                    approve_case(db, first.id, "user", key, approval, review_settings)
                approve_case(
                    db,
                    first.id,
                    "user",
                    key,
                    approval.model_copy(
                        update={"coverage_token": attestation.value.detail["coverage_token"]}
                    ),
                    review_settings,
                )
                notification = Notification(
                    kind="case_available",
                    key=uuid4().hex,
                    occurred_at=func.clock_timestamp(),
                    case_id=first.id,
                )
                db.add(notification)
                db.flush()
                db.add(
                    NotificationDelivery(
                        notification_id=notification.id,
                        role="user",
                        published_at=notification.published_at,
                    )
                )
                db.commit()

            def census() -> tuple:
                tables = (
                    "audit_events",
                    "duplicate_candidates",
                    "duplicate_decisions",
                    "case_revisions",
                    "clinical_decisions",
                    "case_reports",
                    "notifications",
                    "notification_deliveries",
                )
                with owner.connect() as connection:
                    return tuple(
                        connection.scalar(
                            text(
                                "SELECT jsonb_agg(to_jsonb(r) ORDER BY to_jsonb(r)::text) "
                                f"FROM {table} r"
                            )
                        )
                        for table in tables
                    )

            before = census()
            assert all(before)
            command.upgrade(config, "0017")
            assert census() == before
            command.downgrade(config, "0016")
            assert census() == before
            command.upgrade(config, "0017")
            with owner.connect() as conn, conn.begin() as tx:
                with Session(conn) as db:
                    submit(
                        db,
                        "user",
                        uuid4().hex,
                        ExportScope.model_validate(
                            {
                                "kind": "date_range",
                                "first_date": "2026-01-01",
                                "last_date": "2026-01-01",
                            }
                        ),
                        filters={},
                        refresh=False,
                        max_days=31,
                        max_queued=100,
                    )
                    db.commit()
                migration = import_module("migrations.versions.0017_activity_exports")
                with Operations.context(MigrationContext.configure(conn)):
                    with pytest.raises(RuntimeError, match="refusing to drop export data"):
                        migration.downgrade()
                tx.rollback()
        finally:
            owner.dispose()
            application.dispose()
