"""PostgreSQL integration: migrations, models, role permissions and the audit trail.

Everything written here is rolled back, so no event stays in the append-only table.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app import auth
from app.audit import Event, record_event
from app.case_reports import approved_sheet, download
from app.clinical_decisions import Approval, Rejection, approve_case, reject_case
from app.clinical_draft import load_draft
from app.clinical_edits import DraftEdit, save_draft
from app.config import Settings
from app.field_values import effective_value_sql
from app.main import app
from app.models import (
    Article,
    AuditEvent,
    Base,
    Case,
    CaseField,
    CaseReport,
    CaseRevision,
    CaseSchema,
    Journal,
    SearchRun,
    Source,
)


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
    def ours(name: str | None, kind: str, parents: dict) -> bool:
        # The checkpointer's tables (migration 0007) belong to the library and have no model.
        return not (kind == "table" and name and name.startswith("checkpoint"))

    with engines[0].connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_name": ours})
        assert compare_metadata(context, Base.metadata) == []


def test_clinical_value_sql_masks_original_and_preserves_legacy(session: Session) -> None:
    case = new_case(session)
    field_id = session.scalar(
        select(CaseSchema.id).where(CaseSchema.field_key == "active_substance")
    )
    field = CaseField(case_id=case.id, field_id=field_id, ai_value="original")
    session.add(field)
    value = select(effective_value_sql()).where(CaseField.case_id == case.id)
    assert session.scalar(value) == "original"
    field.operator_value = ["legacy"]
    assert session.scalar(value) == ["legacy"]
    field.correction_state = "cleared"
    field.operator_value = None
    assert session.scalar(value) is None
    assert field.ai_value == "original"


def test_t24_upgrade_preserves_legacy_values_and_downgrade_protects_history(
    engines, drop_notification_schema
):
    from importlib import import_module

    from alembic.operations import Operations

    migration = import_module("migrations.versions.0015_clinical_review")
    with engines[0].connect() as connection, connection.begin() as transaction:
        drop_notification_schema(connection)
        with Session(connection) as db:
            case = new_case(db)
            field_id = db.scalar(
                select(CaseSchema.id).where(CaseSchema.field_key == "active_substance")
            )
            case_id = case.id
            db.add(
                CaseField(
                    case_id=case_id,
                    field_id=field_id,
                    ai_value="original",
                    operator_value=["legacy correction"],
                )
            )
            db.commit()
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
            migration.upgrade()
            with Session(connection) as db:
                field = db.get_one(CaseField, (case_id, field_id))
                assert field.ai_value == "original"
                assert field.operator_value == ["legacy correction"]
                assert field.correction_state is None
                field.correction_state = "cleared"
                field.operator_value = None
                db.commit()
            with pytest.raises(RuntimeError, match="refusing downgrade"):
                migration.downgrade()
        transaction.rollback()


def test_0019_maps_the_old_seriousness_words_both_ways(engines):
    from importlib import import_module

    from alembic.operations import Operations

    migration = import_module("migrations.versions.0019_seriousness_levels")
    with engines[0].connect() as connection, connection.begin() as transaction:
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()  # the two old words, no proposal fields
            with Session(connection) as db:
                old = db.scalar(select(CaseSchema).where(CaseSchema.field_key == "seriousness"))
                assert old.definition["values"] == ["serious", "non_serious"]
                assert "derived_from" not in old.definition
                first, second = new_case(db), new_case(db)
                first.seriousness, second.seriousness = "serious", "non_serious"
                db.add_all(
                    [
                        CaseField(case_id=first.id, field_id=old.id, ai_value="serious"),
                        CaseField(
                            case_id=second.id,
                            field_id=old.id,
                            ai_value="serious",
                            operator_value="non_serious",
                        ),
                    ]
                )
                ids = (first.id, second.id, old.id)
                db.commit()
            migration.upgrade()
            with Session(connection) as db:
                first, second = (db.get_one(Case, case_id) for case_id in ids[:2])
                assert (first.seriousness, second.seriousness) == ("other_serious", "not_serious")
                fields = [db.get_one(CaseField, (case_id, ids[2])) for case_id in ids[:2]]
                assert [f.ai_value for f in fields] == ["other_serious", "other_serious"]
                assert [f.operator_value for f in fields] == [None, "not_serious"]
                new_definition = db.get_one(CaseSchema, ids[2]).definition
                assert new_definition["values"] == [
                    "fatal_life_threatening",
                    "other_serious",
                    "not_serious",
                ]
                assert new_definition["derived_from"] == "reported_term"
                criterion = db.scalar(
                    select(CaseSchema).where(CaseSchema.field_key == "seriousness_criterion")
                )
                assert criterion.definition["derived_from"] == "reported_term"
        transaction.rollback()


def test_clinical_revisions_cannot_be_updated_or_deleted(session: Session) -> None:
    case = new_case(session)
    session.add(
        CaseRevision(
            case_id=case.id, version=1, schema_version="test", snapshot={}, actor_role="user"
        )
    )
    session.flush()
    assert (
        sqlstate(session, f"UPDATE case_revisions SET version = 2 WHERE case_id = {case.id}")
        == "23001"
    )
    assert sqlstate(session, f"DELETE FROM case_revisions WHERE case_id = {case.id}") == "23001"


def test_opening_clinical_draft_does_not_save_revision_or_change_status(session: Session) -> None:
    case = new_case(session)
    draft = load_draft(session, case.id)
    assert draft is not None
    assert draft.version == 0
    assert draft.saved_at is None
    assert draft.citation == draft.citation_original
    assert case.status == "to_be_reviewed"
    assert {"dose", "frequency"}.issubset({field.key for field in draft.fields})
    assert (
        session.scalar(
            select(func.count()).select_from(CaseRevision).where(CaseRevision.case_id == case.id)
        )
        == 0
    )


def test_saving_draft_masks_ai_requeues_and_replays(session: Session) -> None:
    case = new_case(session)
    field_id = session.scalar(
        select(CaseSchema.id).where(CaseSchema.field_key == "active_substance")
    )
    field = CaseField(case_id=case.id, field_id=field_id, ai_value="original")
    session.add(field)
    session.flush()
    edit = DraftEdit.model_validate(
        {
            "expected_version": 0,
            "fields": {"active_substance": {"state": "cleared"}},
            "citation": {"title": "Revised title"},
        }
    )
    saved = save_draft(session, case.id, "user", "test-draft-key-01", edit)
    session.flush()
    assert saved.version == 1
    assert saved.case.status == "in_progress"
    assert saved.citation.title == "Revised title"
    assert saved.citation_original.title == "t"
    assert field.ai_value == "original"
    assert field.correction_state == "cleared"
    assert save_draft(session, case.id, "user", "test-draft-key-01", edit) == saved
    assert load_draft(session, case.id) == saved


def test_direct_clinical_approval_requires_current_disclosure(session: Session) -> None:
    case = new_case(session)
    case.synthetic_fixture = True
    settings = Settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32)
    request = Approval(
        expected_version=0,
        justification="Synthetic review",
        attested=True,
        citation={"title": "Reviewed citation"},
    )
    with pytest.raises(HTTPException) as error, session.begin_nested():
        approve_case(session, case.id, "user", "approval-key-0001", request, settings)
    assert error.value.detail["code"] == "coverage_changed"
    assert case.status == "to_be_reviewed"
    confirmed = request.model_copy(update={"coverage_token": error.value.detail["coverage_token"]})
    changed = Approval.model_validate(
        {
            **confirmed.model_dump(),
            "fields": {"dose": {"state": "set", "value": "5 mg"}},
        }
    )
    with pytest.raises(HTTPException) as obsolete, session.begin_nested():
        approve_case(session, case.id, "user", "approval-key-0001", changed, settings)
    assert obsolete.value.detail["code"] == "coverage_changed"
    assert case.status == "to_be_reviewed"
    decision = approve_case(session, case.id, "user", "approval-key-0001", confirmed, settings)
    assert decision.outcome == "approved"
    assert (
        approve_case(session, case.id, "user", "approval-key-0001", confirmed, settings) == decision
    )
    result = approved_sheet(session, case.id)
    assert result.report.state == "pending"
    assert result.justification == "Synthetic review"
    assert result.sheet.citation.title == "Reviewed citation"


def test_approval_is_open_to_real_cases_only_when_the_setting_is_on(session: Session) -> None:
    """ADR 0029: no fixture marker and no screening or extraction flag is needed any more."""
    case = new_case(session)
    request = Approval(expected_version=0, justification="Review", attested=True)
    off = Settings(synthetic_clinical_approval_enabled=False, jwt_secret="x" * 32)
    with pytest.raises(HTTPException) as closed, session.begin_nested():
        approve_case(session, case.id, "user", "approval-key-0002", request, off)
    assert closed.value.detail["code"] == "synthetic_approval_disabled"
    on = Settings(
        synthetic_clinical_approval_enabled=True,
        screening_enabled=True,
        extraction_enabled=True,
        jwt_secret="x" * 32,
    )
    with pytest.raises(HTTPException) as open_, session.begin_nested():
        approve_case(session, case.id, "user", "approval-key-0002", request, on)
    assert open_.value.detail["code"] == "coverage_changed"
    assert case.status == "to_be_reviewed"


def test_report_download_validates_integrity_and_audits_each_delivery(
    session: Session, tmp_path, monkeypatch
):
    import hashlib

    from app import case_routes

    case = new_case(session)
    case.synthetic_fixture = True
    settings = Settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32)
    request = Approval(expected_version=0, justification="Synthetic review", attested=True)
    with pytest.raises(HTTPException) as error, session.begin_nested():
        approve_case(session, case.id, "user", "approval-key-download", request, settings)
    confirmed = request.model_copy(update={"coverage_token": error.value.detail["coverage_token"]})
    approve_case(session, case.id, "user", "approval-key-download", confirmed, settings)
    report = session.scalars(select(CaseReport).where(CaseReport.case_id == case.id)).one()
    report.state = "available"
    report.storage_key = f"{report.id}-{uuid4().hex}.docx"
    data = b"synthetic immutable artifact"
    report.size, report.sha256 = len(data), hashlib.sha256(data).hexdigest()
    directory = tmp_path / "reports"
    directory.mkdir()
    path = directory / report.storage_key
    path.write_bytes(data)
    for _ in range(2):
        response = download(session, case.id, report.id, "user", tmp_path)
        assert response.body == data
        assert response.headers["cache-control"] == "private, no-store"
    url = f"/cases/{case.id}/reports/{report.id}/download"

    @contextmanager
    def failing_commit_session():
        with session.begin_nested():
            with monkeypatch.context() as fault:

                def fail_commit():
                    raise RuntimeError("Synthetic audit commit failure")

                fault.setattr(session, "commit", fail_commit)
                yield session

    with monkeypatch.context() as fault:
        fault.setenv("STORAGE_PATH", str(tmp_path))
        fault.setattr(case_routes, "get_session", failing_commit_session)
        fault.setitem(
            app.dependency_overrides, auth.require_user, lambda: auth.SessionInfo(role="user")
        )
        response = TestClient(app, raise_server_exceptions=False).get(url)
        assert response.status_code == 500
        assert "content-disposition" not in response.headers
        assert data not in response.content
    path.write_bytes(b"damaged")
    with pytest.raises(HTTPException) as unavailable:
        download(session, case.id, report.id, "user", tmp_path)
    assert unavailable.value.detail["code"] == "report_unavailable"
    assert (
        session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.case_id == case.id, AuditEvent.action == "case.report_downloaded")
        )
        == 2
    )


def test_clinical_rejection_keeps_the_sheet_and_replays(session: Session) -> None:
    case = new_case(session)
    request = Rejection(expected_version=0, reason="  Synthetic decision  ")
    result = reject_case(session, case.id, "superadmin", "reject-key-test-001", request)
    assert result.outcome == "excluded_rejected"
    assert case.rejection_reason == "Synthetic decision"
    assert session.get(CaseRevision, (case.id, result.version)) is not None
    assert load_draft(session, case.id) is None
    assert reject_case(session, case.id, "superadmin", "reject-key-test-001", request) == result


@pytest.mark.parametrize(
    "first,second",
    [
        ("save", "save"),
        ("save", "reject"),
        ("reject", "save"),
        ("save", "approve"),
        ("approve", "save"),
        ("approve", "approve"),
        ("approve", "reject"),
        ("reject", "approve"),
        ("t22", "approve"),
        ("approve", "t22"),
        ("t22", "reject"),
        ("reject", "t22"),
        ("t22", "save"),
        ("save", "t22"),
        ("t23", "approve"),
        ("approve", "t23"),
        ("t23", "reject"),
        ("reject", "t23"),
        ("t23", "save"),
        ("save", "t23"),
    ],
)
def test_concurrent_clinical_writers_serialize_on_the_case(engines, first, second):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from time import monotonic, sleep
    from types import SimpleNamespace

    from agent.case_dedup import persist
    from app.duplicate_decisions import DecisionRequest, decide
    from app.duplicate_detail import view
    from app.models import CaseDuplicateCandidate

    engine = engines[1]
    settings = Settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32)
    approval = Approval(expected_version=0, justification="Synthetic concurrency", attested=True)
    with Session(engine) as db:
        case = new_case(db)
        case_id = case.id
        case.synthetic_fixture = True
        if {"t22", "t23"}.intersection((first, second)):
            other = new_case(db)
            endpoints = [
                SimpleNamespace(
                    case_id=item.id, article_id=item.article_id, profile={"revision": "test"}
                )
                for item in (case, other)
            ]
        if "t23" in (first, second):
            now = datetime.now(UTC)
            for item, days in ((case, 4), (other, 2)):
                search = SearchRun(
                    trigger="manual",
                    started_at=now - timedelta(days=days),
                    finished_at=now - timedelta(days=days - 1),
                    outcome="succeeded",
                )
                db.add(search)
                db.flush()
                record_event(
                    db,
                    Event(
                        actor_type="agent",
                        action="case.created",
                        search_run_id=search.id,
                        article_id=item.article_id,
                        case_id=item.id,
                        new_value={"status": item.status},
                    ),
                )
            persist(db, *endpoints, None, {"input_fingerprints": ["synthetic"]}, "test", "test")
            candidate = db.scalars(
                select(CaseDuplicateCandidate).where(CaseDuplicateCandidate.case_low_id == case_id)
            ).one()
            candidate_id = candidate.id
            confirmation = DecisionRequest(
                outcome="confirmed",
                excluded_case_id=case_id,
                justification="Synthetic exclusion",
                review_version=view(db, "case", candidate).review_version,
            )
        db.flush()
        if "approve" in (first, second):
            with pytest.raises(HTTPException) as disclosure, db.begin_nested():
                approve_case(db, case_id, "user", uuid4().hex, approval, settings)
            approval = approval.model_copy(
                update={"coverage_token": disclosure.value.detail["coverage_token"]}
            )
        db.commit()
    start = Barrier(2, timeout=5)
    contender_pid = None

    def run(command, leader):
        nonlocal contender_pid
        with Session(engine) as db:
            if leader:
                db.scalar(select(Case.id).where(Case.id == case_id).with_for_update(key_share=True))
            else:
                contender_pid = db.scalar(select(func.pg_backend_pid()))
            start.wait()
            if leader:
                deadline = monotonic() + 5
                while not db.scalar(select(func.pg_blocking_pids(contender_pid))):
                    assert monotonic() < deadline, "The second transaction never waited on the lock"
                    sleep(0.01)
            try:
                if command == "save":
                    save_draft(db, case_id, "user", uuid4().hex, DraftEdit(expected_version=0))
                elif command == "approve":
                    approve_case(db, case_id, "user", uuid4().hex, approval, settings)
                elif command == "t22":
                    db.execute(
                        select(Case.id)
                        .where(Case.id.in_([item.case_id for item in endpoints]))
                        .order_by(Case.id)
                        .with_for_update(key_share=True)
                    ).all()
                    persist(
                        db, *endpoints, None, {"input_fingerprints": ["synthetic"]}, "test", "test"
                    )
                elif command == "t23":
                    decide(db, "case", candidate_id, "user", uuid4().hex, confirmation)
                else:
                    reject_case(
                        db,
                        case_id,
                        "user",
                        uuid4().hex,
                        Rejection(expected_version=0, reason="Synthetic concurrent rejection"),
                    )
                db.commit()
                return "committed"
            except HTTPException as error:
                return error.detail["code"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        leader = pool.submit(run, first, True)
        follower = pool.submit(run, second, False)
        assert leader.result(timeout=10) == "committed"
        expected = (
            "duplicate_review_blocked"
            if first == "t22"
            else "committed"
            if second == "t22"
            else "stale_version"
            if first == "save"
            else "terminal_state"
        )
        outcome = follower.result(timeout=10)
        if second == "t23":
            allowed = {
                "reject": ("review_closed",),
                "approve": ("review_stale", "case_not_eligible"),
                "save": ("review_stale", "committed"),
            }
            assert outcome in allowed[first]
        else:
            assert outcome == expected
    with Session(engine) as db:
        if first == "approve":
            assert db.get_one(Case, case_id).status == "approved"
        elif first == "t23":
            assert db.get_one(Case, case_id).status == "excluded_duplicate"


def test_report_recovers_after_publication_before_finalization(engines, monkeypatch, tmp_path):
    import os

    from docx import Document
    from sqlalchemy import update

    from app import case_reports

    with engines[1].connect() as connection, connection.begin() as tx:

        @contextmanager
        def job_session():
            with Session(connection, join_transaction_mode="create_savepoint") as db:
                yield db

        with job_session() as db:
            case = new_case(db)
            case.synthetic_fixture = True
            db.get_one(Article, case.article_id).title = "Synthetic\x01legacy citation β"
            settings = Settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32)
            approval = Approval(expected_version=0, justification="Synthetic review", attested=True)
            with pytest.raises(HTTPException) as disclosure, db.begin_nested():
                approve_case(db, case.id, "user", "report-crash-test-key", approval, settings)
            confirmed = approval.model_copy(
                update={"coverage_token": disclosure.value.detail["coverage_token"]}
            )
            approve_case(db, case.id, "user", "report-crash-test-key", confirmed, settings)
            report_id = db.scalars(select(CaseReport.id).where(CaseReport.case_id == case.id)).one()
            db.execute(
                update(CaseReport)
                .where(CaseReport.id != report_id)
                .values(available_at=datetime(2099, 1, 1, tzinfo=UTC))
            )
            db.commit()
        monkeypatch.setattr(case_reports, "get_session", job_session)
        replace = os.replace

        def interrupt_after_replace(source, target):
            replace(source, target)
            raise SystemExit("Synthetic worker interruption")

        with monkeypatch.context() as fault:
            fault.setattr(case_reports.os, "replace", interrupt_after_replace)
            with pytest.raises(SystemExit, match="Synthetic worker interruption"):
                case_reports.process_report(tmp_path)
        [orphan] = list((tmp_path / "reports").glob("*.docx"))
        with job_session() as db:
            report = db.get_one(CaseReport, report_id)
            assert report.state == "generating" and report.storage_key is None
            report.available_at = datetime(2000, 1, 1, tzinfo=UTC)
            db.commit()
        assert case_reports.process_report(tmp_path)
        with job_session() as db:
            report = db.get_one(CaseReport, report_id)
            assert report.state == "available" and report.storage_key != orphan.name
            assert report.attempts == 2
            document = Document(tmp_path / "reports" / report.storage_key)
            assert any(
                "Synthetic\ufffdlegacy citation β" in paragraph.text
                for paragraph in document.paragraphs
            )
            revision = db.get_one(CaseRevision, (report.case_id, 1))
            assert revision.snapshot["citation"]["title"] == "Synthetic\x01legacy citation β"
            assert db.get_one(Article, db.get_one(Case, report.case_id).article_id).title == (
                "Synthetic\x01legacy citation β"
            )
        tx.rollback()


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
