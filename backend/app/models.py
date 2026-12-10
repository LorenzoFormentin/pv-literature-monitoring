"""SQLAlchemy models. The schema is created and changed only by the Alembic migrations;
tests/test_postgres.py checks that the two stay aligned."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    event,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.article_keys_v1 import doi_key, sha256_key, title_key


class Base(DeclarativeBase):
    type_annotation_map = {
        int: BigInteger,
        str: Text,
        datetime: DateTime(timezone=True),
        list[str]: ARRAY(Text),
        list[int]: ARRAY(BigInteger),
        dict[str, Any]: JSONB(none_as_null=True),
        Any: JSONB(none_as_null=True),
    }


def pk() -> Mapped[int]:
    return mapped_column(Identity(), primary_key=True)


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (
        Index(
            "uq_sources_name_normalized",
            text(r"lower(btrim(regexp_replace(name, '\s+', ' ', 'g')))"),
            unique=True,
        ),
    )

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(unique=True)
    url: Mapped[str | None]
    source_type: Mapped[str | None]
    access_type: Mapped[str | None]
    adapter: Mapped[str | None]
    active: Mapped[bool] = mapped_column(server_default=false())
    last_checked_at: Mapped[datetime | None]
    last_check_result: Mapped[str | None]


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        Index(
            "uq_products_active_ingredient_normalized",
            text(r"lower(btrim(regexp_replace(active_ingredient, '\s+', ' ', 'g')))"),
            unique=True,
        ),
    )

    id: Mapped[int] = pk()
    active_ingredient: Mapped[str] = mapped_column(unique=True)
    brand_names: Mapped[list[str]] = mapped_column(server_default="{}")
    synonyms: Mapped[list[str]] = mapped_column(server_default="{}")


class SearchRun(Base):
    __tablename__ = "search_runs"
    __table_args__ = (
        Index(
            "uq_search_runs_open",
            text("(finished_at IS NULL)"),
            unique=True,
            postgresql_where=text("finished_at IS NULL"),
        ),
    )

    id: Mapped[int] = pk()
    trigger: Mapped[str]
    requested_by: Mapped[str | None]
    started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]
    source_ids: Mapped[list[int]] = mapped_column(server_default="{}")
    counts: Mapped[dict[str, Any] | None]
    outcome: Mapped[str | None]


class Journal(Base):
    __tablename__ = "journals"
    __table_args__ = (
        Index(
            "uq_journals_name",
            text(r"lower(btrim(regexp_replace(name, '\s+', ' ', 'g')))"),
            unique=True,
        ),
    )

    id: Mapped[int] = pk()
    name: Mapped[str]


class Article(Base):
    __tablename__ = "articles"
    __table_args__ = (
        Index("uq_articles_source_url", "source_id", "url", unique=True),
        Index("ix_articles_doi_key", func.md5(text("doi_key"))),
        Index("ix_articles_title_key", func.md5(text("title_key"))),
    )

    id: Mapped[int] = pk()
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"), index=True)
    search_run_id: Mapped[int | None] = mapped_column(ForeignKey("search_runs.id"), index=True)
    journal_id: Mapped[int | None] = mapped_column(ForeignKey("journals.id"), index=True)
    title: Mapped[str]
    abstract: Mapped[str | None]
    authors: Mapped[list[str] | None]
    publication_year: Mapped[int | None] = mapped_column(Integer)
    volume: Mapped[str | None]
    pages: Mapped[str | None]
    doi: Mapped[str | None]
    url: Mapped[str | None]
    publication_date: Mapped[date | None]
    discovered_at: Mapped[datetime]
    sha256: Mapped[str | None] = mapped_column(String(64))
    storage_path: Mapped[str | None]
    status: Mapped[str]
    doi_key: Mapped[str | None]
    title_key: Mapped[str | None]
    sha256_key: Mapped[str | None] = mapped_column(String(64), index=True)


@event.listens_for(Article, "before_insert")
@event.listens_for(Article, "before_update")
def set_article_keys(mapper: object, connection: object, article: Article) -> None:
    article.doi_key = doi_key(article.doi)
    article.title_key = title_key(article.title)
    article.sha256_key = sha256_key(article.sha256)


class DuplicateCandidate(Base):
    __tablename__ = "duplicate_candidates"
    __table_args__ = (
        CheckConstraint("article_low_id < article_high_id", name="ck_duplicate_article_order"),
        UniqueConstraint("article_low_id", "article_high_id", name="uq_duplicate_articles"),
    )

    id: Mapped[int] = pk()
    article_low_id: Mapped[int] = mapped_column(ForeignKey("articles.id"))
    article_high_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    origin_article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"))
    search_run_id: Mapped[int | None] = mapped_column(ForeignKey("search_runs.id"))
    evidence: Mapped[dict[str, Any]]
    created_at: Mapped[datetime | None]


class ArticleDedupJob(Base):
    __tablename__ = "article_dedup_jobs"

    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), primary_key=True)
    search_run_id: Mapped[int | None] = mapped_column(ForeignKey("search_runs.id"))
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    available_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    completed_at: Mapped[datetime | None]
    outcome: Mapped[str]
    policy_hash: Mapped[str | None]
    deferred_modes: Mapped[bool] = mapped_column(server_default=false())


class CaseSchema(Base):
    __tablename__ = "case_schema"

    id: Mapped[int] = pk()
    field_key: Mapped[str] = mapped_column(unique=True)
    definition: Mapped[dict[str, Any]]


class Case(Base):
    """A record: one possible adverse case. An article can hold several."""

    __tablename__ = "cases"
    __table_args__ = (UniqueConstraint("id", "article_id", name="uq_cases_id_article_id"),)

    id: Mapped[int] = pk()
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    type: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="to_be_reviewed")
    seriousness: Mapped[str | None]
    seriousness_criterion: Mapped[str | None]
    priority: Mapped[str | None]  # legacy, never written since 0019: computed when read (ADR 0027)
    day_zero: Mapped[date]
    rejection_reason: Mapped[str | None]
    synthetic_fixture: Mapped[bool] = mapped_column(server_default=false())


CorrectionState = Literal["inherit", "set", "cleared", "unknown", "not_applicable"]


class CaseField(Base):
    __tablename__ = "case_fields"
    __table_args__ = (
        CheckConstraint(
            "correction_state IN ('inherit', 'set', 'cleared', 'unknown', 'not_applicable')",
            name="ck_case_field_correction_state",
        ),
    )

    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    field_id: Mapped[int] = mapped_column(
        ForeignKey("case_schema.id"), primary_key=True, index=True
    )
    ai_value: Mapped[Any | None]
    operator_value: Mapped[Any | None]
    correction_state: Mapped[CorrectionState | None] = mapped_column(Text)
    operator_passage: Mapped[Any | None]
    passage: Mapped[Any | None]
    model: Mapped[str | None]
    prompt_version: Mapped[str | None]


class CaseRevision(Base):
    """A saved clinical sheet, including the field definitions used to validate it."""

    __tablename__ = "case_revisions"
    __table_args__ = (CheckConstraint("version > 0", name="ck_case_revision_positive"),)

    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    schema_version: Mapped[str]
    snapshot: Mapped[dict[str, Any]]
    actor_role: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class DraftRequest(Base):
    """A completed save for HTTP replay, including saves that changed no fields."""

    __tablename__ = "case_draft_requests"

    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    actor_role: Mapped[str]
    request_hash: Mapped[str]
    response: Mapped[dict[str, Any]]


class ClinicalDecision(Base):
    __tablename__ = "clinical_decisions"
    __table_args__ = (
        CheckConstraint("outcome IN ('approved', 'excluded_rejected')", name="ck_clinical_outcome"),
        ForeignKeyConstraint(
            ["case_id", "version"], ["case_revisions.case_id", "case_revisions.version"]
        ),
    )

    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    version: Mapped[int]
    outcome: Mapped[str]
    previous_status: Mapped[str]
    actor_role: Mapped[str]
    reason: Mapped[str]
    key: Mapped[str]
    request_hash: Mapped[str]
    facts: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class CaseReport(Base):
    __tablename__ = "case_reports"
    __table_args__ = (UniqueConstraint("case_id", "version", name="uq_case_report_version"),)

    id: Mapped[int] = pk()
    case_id: Mapped[int] = mapped_column(ForeignKey("clinical_decisions.case_id"))
    version: Mapped[int] = mapped_column(server_default=text("1"))
    template_version: Mapped[str]
    template_digest: Mapped[str]
    state: Mapped[str] = mapped_column(server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    lease: Mapped[str | None]
    available_at: Mapped[datetime] = mapped_column(server_default=func.now())
    generated_at: Mapped[datetime | None]
    storage_key: Mapped[str | None]
    sha256: Mapped[str | None]
    size: Mapped[int | None]
    diagnostic: Mapped[str | None]


class IndexingJob(Base):
    __tablename__ = "indexing_jobs"
    __table_args__ = (
        CheckConstraint("(article_id IS NULL) <> (case_id IS NULL)", name="ck_indexing_job_target"),
        Index(
            "ix_indexing_jobs_due",
            "available_at",
            "id",
            postgresql_where=text("completed_at IS NULL"),
        ),
    )

    id: Mapped[int] = pk()
    article_id: Mapped[int | None] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), unique=True
    )
    case_id: Mapped[int | None] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"), unique=True
    )
    search_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("search_runs.id", ondelete="SET NULL")
    )
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    available_at: Mapped[datetime] = mapped_column(server_default=func.now())
    completed_at: Mapped[datetime | None]
    last_error: Mapped[str | None]
    vector_profile: Mapped[dict[str, Any] | None]


class CaseDedupJob(Base):
    __tablename__ = "case_dedup_jobs"

    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    search_run_id: Mapped[int | None] = mapped_column(ForeignKey("search_runs.id"))
    revision: Mapped[str | None]
    input_revision: Mapped[str | None]
    policy_hash: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    available_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    completed_at: Mapped[datetime | None]
    lease: Mapped[str | None]
    outcome: Mapped[str] = mapped_column(server_default=text("'deferred'"))
    coverage: Mapped[dict[str, Any] | None]
    pending_case_ids: Mapped[list[int]] = mapped_column(server_default="{}")


class CaseDuplicateCandidate(Base):
    __tablename__ = "case_duplicate_candidates"
    __table_args__ = (
        CheckConstraint("case_low_id < case_high_id", name="ck_duplicate_case_order"),
        CheckConstraint(
            "origin_case_id IN (case_low_id, case_high_id)", name="ck_duplicate_case_origin"
        ),
        UniqueConstraint("case_low_id", "case_high_id", name="uq_duplicate_cases"),
        CheckConstraint(
            "(field_similarity IS NULL"
            " OR (field_similarity >= 0 AND field_similarity <= 1 AND fields_compared > 0))"
            " AND (fields_compared IS NULL"
            " OR (fields_compared >= 0 AND fields_total >= fields_compared))",
            name="ck_case_pair_field_similarity",
        ),
    )

    id: Mapped[int] = pk()
    case_low_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    case_high_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), index=True)
    origin_case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    search_run_id: Mapped[int | None] = mapped_column(ForeignKey("search_runs.id"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # T32 (ADR 0032): equal-weight field similarity, written once when the pair is created.
    # All null: pair older than T32. fields_compared null: not computed (service error).
    field_similarity: Mapped[float | None] = mapped_column(Float)
    fields_compared: Mapped[int | None] = mapped_column(Integer)
    fields_total: Mapped[int | None] = mapped_column(Integer)


class CaseDuplicateEvidence(Base):
    __tablename__ = "case_duplicate_evidence"
    __table_args__ = (
        UniqueConstraint("candidate_id", "fingerprint", name="uq_case_duplicate_evidence"),
    )

    id: Mapped[int] = pk()
    candidate_id: Mapped[int] = mapped_column(ForeignKey("case_duplicate_candidates.id"))
    fingerprint: Mapped[str]
    origin_case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    search_run_id: Mapped[int | None] = mapped_column(ForeignKey("search_runs.id"))
    details: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class CaseDuplicateExplanation(Base):
    __tablename__ = "case_duplicate_explanations"
    __table_args__ = (
        UniqueConstraint("evidence_id", "prompt_version", name="uq_case_duplicate_explanation"),
    )

    id: Mapped[int] = pk()
    evidence_id: Mapped[int] = mapped_column(ForeignKey("case_duplicate_evidence.id"))
    prompt_version: Mapped[str]
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    available_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    completed_at: Mapped[datetime | None]
    lease: Mapped[str | None]
    outcome: Mapped[str] = mapped_column(server_default=text("'pending'"))
    explanation: Mapped[str | None]
    metadata_details: Mapped[dict[str, Any] | None]


class DuplicateDecision(Base):
    __tablename__ = "duplicate_decisions"
    __table_args__ = (
        CheckConstraint(
            "(article_candidate_id IS NULL) <> (case_candidate_id IS NULL)",
            name="ck_duplicate_decision_level",
        ),
        CheckConstraint(
            "outcome IN ('confirmed', 'dismissed') AND length(btrim(justification)) "
            "BETWEEN 1 AND 2000 AND cycle > 0 AND actor_role IN ('user', 'superadmin')",
            name="ck_duplicate_decision_values",
        ),
        CheckConstraint(
            "CASE WHEN case_candidate_id IS NOT NULL AND outcome = 'confirmed' "
            "THEN excluded_case_id IS NOT NULL AND retained_case_id IS NOT NULL "
            "AND excluded_case_id <> retained_case_id AND transition IS NOT NULL "
            "ELSE excluded_case_id IS NULL AND retained_case_id IS NULL AND transition IS NULL END",
            name="ck_duplicate_decision_transition",
        ),
        UniqueConstraint("article_candidate_id", "cycle", name="uq_duplicate_decision_article"),
        UniqueConstraint("case_candidate_id", "cycle", name="uq_duplicate_decision_case"),
    )

    id: Mapped[int] = pk()
    article_candidate_id: Mapped[int | None] = mapped_column(ForeignKey("duplicate_candidates.id"))
    case_candidate_id: Mapped[int | None] = mapped_column(
        ForeignKey("case_duplicate_candidates.id")
    )
    cycle: Mapped[int]
    outcome: Mapped[str]
    justification: Mapped[str]
    actor_role: Mapped[str]
    provenance: Mapped[str]
    idempotency_key: Mapped[str] = mapped_column(unique=True)
    request_hash: Mapped[str]
    review_version: Mapped[str]
    manifest: Mapped[dict[str, Any]]
    rule_version: Mapped[str]
    excluded_case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"), index=True)
    retained_case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"), index=True)
    transition: Mapped[dict[str, Any] | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())


class DuplicatePause(Base):
    """A pause generation and its durable reconciliation/resume work."""

    __tablename__ = "duplicate_pauses"
    __table_args__ = (
        Index(
            "uq_duplicate_pause_active",
            "article_id",
            "kind",
            unique=True,
            postgresql_where=text("completed_at IS NULL"),
        ),
    )

    id: Mapped[int] = pk()
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    search_run_id: Mapped[int] = mapped_column(ForeignKey("search_runs.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    completed_at: Mapped[datetime | None]
    state: Mapped[str]
    kind: Mapped[str] = mapped_column(server_default="duplicate")
    interrupt_id: Mapped[str | None]
    checkpoint_id: Mapped[str | None]
    available_at: Mapped[datetime | None] = mapped_column(index=True)
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    lease: Mapped[str | None]
    diagnostic: Mapped[str | None]


class DuplicateObligation(Base):
    __tablename__ = "duplicate_obligations"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(article_candidate_id, case_candidate_id, clinical_case_id) = 1",
            name="ck_duplicate_obligation_level",
        ),
        UniqueConstraint("pause_id", "article_candidate_id", name="uq_obligation_article"),
        UniqueConstraint("pause_id", "case_candidate_id", name="uq_obligation_case"),
        UniqueConstraint("pause_id", "clinical_case_id", name="uq_obligation_clinical_case"),
    )

    id: Mapped[int] = pk()
    pause_id: Mapped[int] = mapped_column(ForeignKey("duplicate_pauses.id"), index=True)
    article_candidate_id: Mapped[int | None] = mapped_column(
        ForeignKey("duplicate_candidates.id"), index=True
    )
    case_candidate_id: Mapped[int | None] = mapped_column(
        ForeignKey("case_duplicate_candidates.id"), index=True
    )
    cycle: Mapped[int]
    clinical_case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"), index=True)
    resolution: Mapped[str | None]


class ArticleGraphExecution(Base):
    __tablename__ = "article_graph_executions"

    # This coordination record is written on the checkpointer connection, which
    # has its own transaction boundary. Durable review records enforce their FKs.
    article_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    search_run_id: Mapped[int]
    backend_pid: Mapped[int] = mapped_column(Integer)
    backend_start: Mapped[datetime]


class ScreeningResult(Base):
    """One judgement of llm_screening. A call that did not judge leaves only an audit event."""

    __tablename__ = "screening_results"

    id: Mapped[int] = pk()
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    search_run_id: Mapped[int | None] = mapped_column(ForeignKey("search_runs.id"), index=True)
    decision: Mapped[str]  # relevant | not_relevant | excluded | safety_information
    reason: Mapped[str]
    excluded_by: Mapped[list[str]] = mapped_column(server_default="{}")
    passages: Mapped[Any] = mapped_column(server_default="[]")  # block, page and position
    criteria_version: Mapped[str]
    prompt_version: Mapped[str]
    model: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = pk()
    kind: Mapped[str]
    key: Mapped[str] = mapped_column(unique=True)
    version: Mapped[int] = mapped_column(server_default=text("1"))
    occurred_at: Mapped[datetime]
    published_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"))
    article_candidate_id: Mapped[int | None] = mapped_column(ForeignKey("duplicate_candidates.id"))
    case_candidate_id: Mapped[int | None] = mapped_column(
        ForeignKey("case_duplicate_candidates.id")
    )
    report_id: Mapped[int | None] = mapped_column(ForeignKey("case_reports.id"))
    run_id: Mapped[int | None] = mapped_column(ForeignKey("search_runs.id"))
    details: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'superadmin')", name="ck_notification_delivery_role"),
        Index("ix_notification_deliveries_feed", "role", "published_at", "notification_id"),
        Index(
            "ix_notification_deliveries_unread",
            "role",
            postgresql_where=text("read_at IS NULL"),
        ),
    )

    notification_id: Mapped[int] = mapped_column(ForeignKey("notifications.id"), primary_key=True)
    role: Mapped[str] = mapped_column(primary_key=True)
    published_at: Mapped[datetime]
    read_at: Mapped[datetime | None]


class NotificationWork(Base):
    __tablename__ = "notification_work"
    __table_args__ = (
        Index("ix_notification_work_entity", "kind", "entity_id"),
        Index(
            "ix_notification_work_ready",
            "available_at",
            "id",
            postgresql_where=text("completed_at IS NULL AND exhausted_at IS NULL"),
        ),
    )

    id: Mapped[int] = pk()
    kind: Mapped[str]
    entity_id: Mapped[int]
    version: Mapped[int] = mapped_column(server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    available_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    diagnostic: Mapped[str | None]
    completed_at: Mapped[datetime | None]
    exhausted_at: Mapped[datetime | None]
    cursor: Mapped[int] = mapped_column(server_default=text("0"))
    details: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))


class NotificationCaseState(Base):
    __tablename__ = "notification_case_state"

    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    state: Mapped[str]
    new_case: Mapped[bool] = mapped_column(server_default=false())
    initial_sent: Mapped[bool] = mapped_column(server_default=false())
    generation: Mapped[int] = mapped_column(server_default=text("0"))
    observed_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())


class ActivityExport(Base):
    __tablename__ = "activity_exports"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'superadmin')", name="ck_activity_exports_role"),
        CheckConstraint(
            "(scope = 'run' AND run_id IS NOT NULL AND range_start IS NULL AND range_end IS NULL)"
            " OR (scope = 'date_range' AND run_id IS NULL AND range_start IS NOT NULL"
            " AND range_end IS NOT NULL AND range_start < range_end)",
            name="ck_activity_exports_scope",
        ),
        CheckConstraint(
            "state IN ('pending', 'capturing', 'captured', 'failed')"
            " AND ((state = 'capturing') = (lease IS NOT NULL))"
            " AND ((state = 'failed') = (failure_code IS NOT NULL))"
            " AND attempts >= 0 AND version > 0 AND projection_version > 0",
            name="ck_activity_exports_state",
        ),
        UniqueConstraint("role", "scope_digest", "version", name="uq_activity_exports_version"),
        Index(
            "ix_activity_exports_due",
            "available_at",
            "id",
            postgresql_where=text("state IN ('pending', 'capturing')"),
        ),
    )

    id: Mapped[int] = pk()
    role: Mapped[str]
    scope: Mapped[str]
    run_id: Mapped[int | None] = mapped_column(ForeignKey("search_runs.id"), index=True)
    range_start: Mapped[datetime | None]
    range_end: Mapped[datetime | None]
    filters: Mapped[dict[str, Any]]
    scope_digest: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer)
    projection_version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    lease: Mapped[str | None]
    available_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    requested_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    failure_code: Mapped[str | None]


class ActivityExportRequest(Base):
    __tablename__ = "activity_export_requests"

    role: Mapped[str] = mapped_column(primary_key=True)
    request_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    request_digest: Mapped[str] = mapped_column(String(64))
    export_id: Mapped[int] = mapped_column(ForeignKey("activity_exports.id"))


class ActivityExportSnapshot(Base):
    __tablename__ = "activity_export_snapshots"
    __table_args__ = (
        CheckConstraint(
            "row_count >= 0 AND byte_count > 0 AND jsonb_typeof(payload) = 'object'",
            name="ck_activity_export_snapshots_payload",
        ),
    )

    export_id: Mapped[int] = mapped_column(ForeignKey("activity_exports.id"), primary_key=True)
    captured_at: Mapped[datetime]
    payload: Mapped[dict[str, Any]]
    row_count: Mapped[int] = mapped_column(Integer)
    byte_count: Mapped[int] = mapped_column(Integer)


class ActivityExportArtifact(Base):
    __tablename__ = "activity_export_artifacts"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "format", "version", name="uq_activity_artifact_version"),
        ForeignKeyConstraint(
            ["snapshot_id", "format", "replaces_version"],
            [
                "activity_export_artifacts.snapshot_id",
                "activity_export_artifacts.format",
                "activity_export_artifacts.version",
            ],
            name="fk_activity_artifact_replaces",
        ),
        CheckConstraint(
            "format IN ('word', 'json') AND version > 0 AND renderer_version > 0"
            " AND schema_version > 0 AND attempts >= 0"
            " AND (replaces_version IS NULL OR replaces_version < version)",
            name="ck_activity_artifact_version",
        ),
        CheckConstraint(
            "state IN ('pending', 'generating', 'available', 'failed')"
            " AND ((state = 'generating') = (lease_until IS NOT NULL))"
            " AND ((state = 'generating') = (attempt_token IS NOT NULL))"
            " AND ((state = 'available') = (storage_key IS NOT NULL))"
            " AND ((state = 'available') = (size IS NOT NULL))"
            " AND ((state = 'available') = (sha256 IS NOT NULL))"
            " AND (size IS NULL OR size > 0)"
            " AND (sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$')",
            name="ck_activity_artifact_state",
        ),
        Index(
            "ix_activity_artifacts_due",
            "available_at",
            "id",
            postgresql_where=text("state IN ('pending', 'generating')"),
        ),
    )

    id: Mapped[int] = pk()
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("activity_export_snapshots.export_id"))
    format: Mapped[str]
    version: Mapped[int] = mapped_column(Integer)
    renderer_version: Mapped[int] = mapped_column(Integer)
    schema_version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    lease_until: Mapped[datetime | None]
    attempt_token: Mapped[str | None]
    available_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    storage_key: Mapped[str | None] = mapped_column(unique=True)
    size: Mapped[int | None]
    sha256: Mapped[str | None] = mapped_column(String(64))
    replaces_version: Mapped[int | None] = mapped_column(Integer)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[Any]


class AuditEvent(Base):
    """Append-only. Write it through app.audit.record_event, never directly."""

    __tablename__ = "audit_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["case_id", "article_id"],
            ["cases.id", "cases.article_id"],
            name="fk_audit_events_case_article",
        ),
        Index("ix_audit_events_entity", "entity_type", "entity_id"),
    )

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp(), index=True)
    actor_type: Mapped[str]
    actor_role: Mapped[str | None]
    action: Mapped[str]
    entity_type: Mapped[str]
    entity_id: Mapped[str]
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"), index=True)
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id"), index=True)
    search_run_id: Mapped[int | None] = mapped_column(ForeignKey("search_runs.id"), index=True)
    old_value: Mapped[Any | None]
    new_value: Mapped[Any | None]
    reason: Mapped[str | None]
    agent_details: Mapped[Any | None]


class SupportTicket(Base):
    __tablename__ = "support_tickets"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'superadmin')", name="ck_support_tickets_role"),
        CheckConstraint(
            "state IN ('pending', 'sending', 'smtp_accepted', 'failed', 'uncertain')",
            name="ck_support_tickets_state",
        ),
        CheckConstraint("attempts BETWEEN 0 AND 3", name="ck_support_tickets_attempts"),
        CheckConstraint(
            "(state = 'sending' AND lease_until IS NOT NULL AND attempt_token IS NOT NULL) "
            "OR (state <> 'sending' AND lease_until IS NULL AND attempt_token IS NULL)",
            name="ck_support_tickets_lease",
        ),
        CheckConstraint(
            "(state = 'smtp_accepted') = (smtp_accepted_at IS NOT NULL)",
            name="ck_support_tickets_accepted",
        ),
        UniqueConstraint("role", "idempotency_key", name="uq_support_tickets_role_key"),
        Index("ix_support_tickets_role_created", "role", "created_at"),
        Index("ix_support_tickets_state_next", "state", "next_attempt_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    role: Mapped[str] = mapped_column()
    subject: Mapped[str] = mapped_column(String(120))
    page: Mapped[str] = mapped_column()
    description: Mapped[str] = mapped_column(String(2000))
    idempotency_key: Mapped[UUID] = mapped_column(Uuid())
    request_digest: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column()
    attempts: Mapped[int] = mapped_column(Integer)
    message_id: Mapped[str] = mapped_column()
    created_at: Mapped[datetime] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column()
    next_attempt_at: Mapped[datetime] = mapped_column()
    lease_until: Mapped[datetime | None] = mapped_column()
    attempt_token: Mapped[UUID | None] = mapped_column(Uuid())
    smtp_accepted_at: Mapped[datetime | None] = mapped_column()
    diagnostic: Mapped[str | None] = mapped_column()
