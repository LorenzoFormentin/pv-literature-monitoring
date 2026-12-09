"""Clinical sheet contracts on the migrated PostgreSQL schema."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from test_postgres import new_case, sqlstate
from test_postgres import session as session

from app import approval_coverage, clinical_decisions
from app.case_detail import load_detail
from app.case_queries import Filters, by_article, by_event, by_journal, status_counts
from app.case_reports import approved_sheet
from app.clinical_decisions import Approval, Rejection, approve_case, reject_case
from app.clinical_draft import load_draft
from app.clinical_edits import DraftEdit, save_draft
from app.config import Settings
from app.field_values import effective_value_sql
from app.models import (
    Article,
    AuditEvent,
    CaseDedupJob,
    CaseField,
    CaseReport,
    CaseRevision,
    CaseSchema,
    ClinicalDecision,
    DraftRequest,
    DuplicateCandidate,
    IndexingJob,
    Journal,
    Product,
)


def field_schema(db, key):
    return db.scalars(select(CaseSchema).where(CaseSchema.field_key == key)).one()


def save(db, case_id, version=0, **changes):
    return save_draft(
        db, case_id, "user", uuid4().hex, DraftEdit(expected_version=version, **changes)
    )


def disclose(db, case_id, approval, settings, key="approval-contract"):
    with pytest.raises(HTTPException) as error, db.begin_nested():
        approve_case(db, case_id, "user", key, approval, settings)
    assert error.value.detail["code"] == "coverage_changed"
    return approval.model_copy(update={"coverage_token": error.value.detail["coverage_token"]})


@pytest.mark.parametrize(
    ("state", "operator", "value"),
    [
        ("inherit", None, "other_serious"),
        ("set", "not_serious", "not_serious"),
        ("cleared", None, None),
        ("unknown", None, None),
        ("not_applicable", None, None),
    ],
)
def test_correction_agrees_in_snapshot_detail_and_sql(session, state, operator, value):
    case = new_case(session)
    original_day = case.day_zero
    schema = field_schema(session, "seriousness")
    passage = [{"block_index": 81, "text": "Synthetic source", "locations": []}]
    stored = CaseField(
        case_id=case.id,
        field_id=schema.id,
        ai_value="other_serious",
        model="synthetic-model",
        prompt_version="synthetic-prompt",
        passage=passage,
    )
    session.add(stored)
    session.flush()
    edit = {"state": state, "value": operator}
    if operator:
        edit["passage_blocks"] = [81]
    saved = save(session, case.id, fields={"seriousness": edit})
    session.flush()
    field = next(field for field in saved.fields if field.key == "seriousness")
    assert field.value == value and field.ai_value == "other_serious"
    assert field.ai_passage == passage and field.ai_model == "synthetic-model"
    assert field.ai_prompt_version == "synthetic-prompt"
    assert field.operator_passage == (passage if operator else None)
    assert (
        session.scalar(
            select(effective_value_sql()).where(
                CaseField.case_id == case.id, CaseField.field_id == schema.id
            )
        )
        == value
    )
    detail = load_detail(session, case.id)
    assert detail.case.seriousness == value and detail.case.day_zero == original_day
    assert saved.case.day_zero == original_day
    if operator:  # computed from the age and the new seriousness, never stored (ADR 0027)
        assert detail.case.priority in ("low", "medium", "high")
        assert saved.case.priority == detail.case.priority
    if value is None:
        assert next(row for row in detail.fields if row.key == schema.field_key).passages == []


def test_saved_schema_and_approval_freeze_definitions(session, monkeypatch):
    subject = new_case(session)
    subject.synthetic_fixture = True
    historical = save(session, subject.id)
    dose = field_schema(session, "dose")
    dose.definition = {**dose.definition, "label": "Synthetic replacement", "active": False}
    frequency = field_schema(session, "frequency")
    frequency.definition = {**frequency.definition, "label": "Synthetic renamed frequency"}
    session.flush()
    current = load_draft(session, new_case(session).id)
    assert current.schema_version != historical.schema_version
    assert "dose" not in {field.key for field in current.fields}
    assert load_draft(session, subject.id).fields == historical.fields
    settings = Settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32)
    approval = Approval(expected_version=1, attested=True, justification="Synthetic approval")
    approved = disclose(session, subject.id, approval, settings)
    approve_case(session, subject.id, "user", "approval-contract", approved, settings)
    frozen = approved_sheet(session, subject.id)
    assert frozen.sheet.fields == historical.fields
    assert frozen.schema_version == historical.schema_version


def test_foreign_passage_cannot_change_sheet(session):
    case, other = new_case(session), new_case(session)
    schema = field_schema(session, "dose")
    session.add(
        CaseField(
            case_id=other.id,
            field_id=schema.id,
            ai_value="5 mg",
            passage=[{"block_index": 94, "text": "Different article", "locations": []}],
        )
    )
    session.flush()
    with pytest.raises(HTTPException) as denied, session.begin_nested():
        save(
            session,
            case.id,
            fields={"dose": {"state": "set", "value": "5 mg", "passage_blocks": [94]}},
        )
    assert denied.value.detail["code"] == "invalid_passage_reference"
    assert load_draft(session, case.id).version == 0


def test_case_citation_isolated_from_sibling_and_acquisition(session, tmp_path):
    from docx import Document

    from app.word_template import render

    first, sibling = new_case(session), new_case(session)
    peer_article_id = sibling.article_id
    sibling.article_id = first.article_id
    first.synthetic_fixture = True
    article = session.get_one(Article, first.article_id)
    article.title = "Original synthetic title"
    article.doi = "10.9999/original"
    article.url = "https://example.test/acquisition"
    article.sha256 = "a" * 64
    pair = DuplicateCandidate(
        article_low_id=first.article_id,
        article_high_id=peer_article_id,
        origin_article_id=first.article_id,
        evidence={"synthetic": "original T21 evidence"},
    )
    session.add(pair)
    session.flush()
    journal = session.get_one(Journal, article.journal_id)
    identity = (
        article.doi,
        article.doi_key,
        article.sha256,
        article.sha256_key,
        article.url,
        journal.name,
    )
    unique = "Revised citation qzzy"
    changed = save(
        session,
        first.id,
        citation={"title": unique, "doi": "10.9999/revised", "journal": "Revised journal"},
    )
    session.flush()
    assert load_draft(session, sibling.id).citation.title == article.title
    assert load_detail(session, first.id).article.title == article.title
    restrict = Filters(article_id=article.id)
    rows, total = by_event(session, restrict, "id", "asc", 1, 10)
    assert total == 2 and [(r.id, r.title) for r in rows] == [
        (first.id, unique),
        (sibling.id, article.title),
    ]
    for query in (unique, "10.9999/revised"):
        matching = Filters(article_id=article.id, q=query)
        rows, total = by_event(session, matching, "id", "asc", 1, 1)
        assert total == 1 and rows[0].id == first.id
        assert status_counts(session, matching)["in_progress"] == 1
        assert status_counts(session, matching, event_view=False)["in_progress"] == 0
    assert by_article(session, restrict, "title", "asc", 1, 10)[0][0].events == 2
    assert by_journal(session, restrict, "name", "asc", 1, 10)[0][0].name == journal.name
    settings = Settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32)
    approval = Approval(
        expected_version=changed.version, attested=True, justification="Synthetic approval"
    )
    confirmed = disclose(session, first.id, approval, settings)
    approve_case(session, first.id, "user", "approval-contract", confirmed, settings)
    sheet = approved_sheet(session, first.id)
    assert sheet.sheet.citation.title == unique
    assert sheet.sheet.citation_original.title == article.title
    session.refresh(pair)
    assert pair.evidence == {"synthetic": "original T21 evidence"}
    assert identity == (
        article.doi,
        article.doi_key,
        article.sha256,
        article.sha256_key,
        article.url,
        journal.name,
    )
    decision = session.get_one(ClinicalDecision, first.id)
    report = tmp_path / "synthetic.docx"
    render(
        report,
        sheet.sheet.model_dump(mode="json"),
        {
            "case_id": first.id,
            "timestamp": decision.created_at,
            "role": decision.actor_role,
            "version": sheet.version,
            "schema": sheet.schema_version,
        },
    )
    assert unique in "\n".join(paragraph.text for paragraph in Document(report).paragraphs)


@pytest.mark.parametrize("stage", ["report_template", "approval_audit", "wake_pauses"])
def test_approval_failure_rolls_back_the_whole_transaction(session, monkeypatch, stage):
    case = new_case(session)
    case.synthetic_fixture = True
    settings = Settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32)
    command = Approval(
        expected_version=0,
        attested=True,
        justification="Synthetic approval",
        fields={"dose": {"state": "set", "value": "5 mg"}},
    )
    confirmed = disclose(session, case.id, command, settings)
    function = {
        "report_template": "template_digest",
        "approval_audit": "record_event",
        "wake_pauses": "wake_pauses_for_approval",
    }[stage]

    def fail(*args):
        raise RuntimeError("Synthetic approval failure")

    monkeypatch.setattr(clinical_decisions, function, fail)
    with pytest.raises(RuntimeError, match="Synthetic approval failure"), session.begin_nested():
        approve_case(session, case.id, "user", "approval-contract", confirmed, settings)
    assert case.status == "to_be_reviewed" and load_draft(session, case.id).version == 0
    for model in (
        CaseRevision,
        CaseField,
        ClinicalDecision,
        CaseReport,
        DraftRequest,
        AuditEvent,
        IndexingJob,
        CaseDedupJob,
    ):
        assert session.scalar(select(model).where(model.case_id == case.id)) is None


def test_replay_obeys_current_authority_and_payload(session):
    case = new_case(session)
    case.synthetic_fixture = True
    edit = DraftEdit(expected_version=0, citation={"title": "Synthetic replay"})
    saved = save_draft(session, case.id, "user", "draft-contract", edit)
    with pytest.raises(HTTPException) as conflict, session.begin_nested():
        save_draft(session, case.id, "superadmin", "draft-contract", edit)
    assert conflict.value.detail["code"] == "idempotency_conflict"
    with pytest.raises(HTTPException) as stale, session.begin_nested():
        save_draft(session, case.id, "user", "different-contract", edit)
    assert stale.value.detail["code"] == "stale_version"
    rejection = Rejection(expected_version=saved.version, reason="Synthetic rejection")
    result = reject_case(session, case.id, "user", "reject-contract", rejection)
    session.flush()
    assert reject_case(session, case.id, "user", "reject-contract", rejection) == result
    change = f"UPDATE clinical_decisions SET reason = 'changed' WHERE case_id = {case.id}"
    assert sqlstate(session, change) == "23001"
    assert sqlstate(session, f"DELETE FROM clinical_decisions WHERE case_id = {case.id}") == "23001"
    with pytest.raises(HTTPException) as terminal, session.begin_nested():
        save_draft(session, case.id, "user", "draft-contract", edit)
    assert terminal.value.detail["code"] == "terminal_state"


def test_secret_rotation_invalidates_uncommitted_disclosure(session):
    case = new_case(session)
    case.synthetic_fixture = True
    settings = Settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32)
    request = Approval(expected_version=0, attested=True, justification="Synthetic approval")
    old = disclose(session, case.id, request, settings)
    fresh = disclose(
        session,
        case.id,
        old,
        settings.model_copy(update={"jwt_secret": Settings(jwt_secret="y" * 32).jwt_secret}),
    )
    assert fresh.coverage_token != old.coverage_token
    assert case.status == "to_be_reviewed"


@pytest.mark.parametrize("historical_catalog", [True, False])
def test_approval_discloses_stale_or_unknown_comparison_catalog(session, historical_catalog):
    from agent.case_similarity import Catalog
    from app.approval_coverage import fingerprint

    case = new_case(session)
    case.synthetic_fixture = True
    product = Product(active_ingredient=uuid4().hex)
    session.add(product)
    session.flush()

    def catalog_version():
        return Catalog(
            session.execute(
                select(Product.active_ingredient, Product.brand_names, Product.synonyms)
            )
        ).version

    catalog_a = catalog_version()
    now = datetime.now(UTC)
    policy_hash = fingerprint(approval_coverage.case_policy().model_dump())
    coverage = {"origin_input_revision": "synthetic-input"}
    if historical_catalog:
        coverage["catalog_version"] = catalog_a
    session.add_all(
        [
            CaseDedupJob(
                case_id=case.id,
                completed_at=now,
                outcome="completed",
                revision="vector-a",
                input_revision="synthetic-input",
                policy_hash=policy_hash,
                coverage=coverage,
            ),
            IndexingJob(case_id=case.id, completed_at=now, vector_profile={"revision": "vector-a"}),
        ]
    )
    settings = Settings(
        synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32, indexing_enabled=True
    )
    request = Approval(expected_version=0, attested=True, justification="Synthetic catalog review")
    old_token = disclose(session, case.id, request, settings)
    original = approval_coverage.describe_coverage(session, case.id, case.article_id, settings)
    assert "comparison_catalog_obsolete" not in original["reasons"]
    assert ("comparison_catalog_unknown" in original["reasons"]) != historical_catalog
    product.synonyms = ["Synthetic catalog change"]
    session.flush()
    catalog_b = catalog_version()
    assert catalog_b != catalog_a
    with pytest.raises(HTTPException) as stale, session.begin_nested():
        approve_case(session, case.id, "user", "approval-contract", old_token, settings)
    assert stale.value.detail["code"] == "coverage_changed"
    latest = stale.value.detail["coverage"]
    reason = "comparison_catalog_obsolete" if historical_catalog else "comparison_catalog_unknown"
    assert reason in latest["reasons"]
    assert latest["catalog_version"] == catalog_b
    assert latest["comparison_catalog_version"] == (catalog_a if historical_catalog else None)
    assert "comparison_input_obsolete" not in latest["reasons"]
    assert "comparison_policy_obsolete" not in latest["reasons"]
    assert latest["comparison_policy_hash"] == latest["case_policy_hash"] == policy_hash
    assert latest["comparison_covered_input_revision"] == latest["comparison_input_revision"]
    new_token = stale.value.detail["coverage_token"]
    assert new_token != old_token.coverage_token
    confirmed = request.model_copy(update={"coverage_token": new_token})
    approve_case(session, case.id, "user", "approval-contract", confirmed, settings)
    assert session.get_one(ClinicalDecision, case.id).facts["coverage"] == latest


def test_approval_replay_still_requires_dev_gate(session):
    case = new_case(session)
    case.synthetic_fixture = True
    settings = Settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32)
    request = Approval(expected_version=0, attested=True, justification="Synthetic approval")
    confirmed = disclose(session, case.id, request, settings)
    assert (
        approve_case(session, case.id, "user", "approval-contract", confirmed, settings).outcome
        == "approved"
    )
    disabled = settings.model_copy(update={"synthetic_clinical_approval_enabled": False})
    with pytest.raises(HTTPException) as denied, session.begin_nested():
        approve_case(session, case.id, "user", "approval-contract", confirmed, disabled)
    assert denied.value.status_code == 403
    changed = confirmed.model_copy(update={"justification": "Synthetic changed justification"})
    with pytest.raises(HTTPException) as conflict, session.begin_nested():
        approve_case(session, case.id, "user", "approval-contract", changed, settings)
    assert conflict.value.detail["code"] == "idempotency_conflict"
