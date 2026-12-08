"""Add explicit operator corrections while preserving T16 field provenance."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "cases",
        sa.Column("synthetic_fixture", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "duplicate_pauses", sa.Column("kind", sa.Text(), nullable=False, server_default="duplicate")
    )
    op.drop_index("uq_duplicate_pause_active", table_name="duplicate_pauses")
    op.create_index(
        "uq_duplicate_pause_active",
        "duplicate_pauses",
        ["article_id", "kind"],
        unique=True,
        postgresql_where=sa.text("completed_at IS NULL"),
    )
    op.add_column("duplicate_obligations", sa.Column("clinical_case_id", sa.BigInteger()))
    op.create_foreign_key(None, "duplicate_obligations", "cases", ["clinical_case_id"], ["id"])
    op.create_index(
        "ix_duplicate_obligations_clinical_case_id", "duplicate_obligations", ["clinical_case_id"]
    )
    op.create_unique_constraint(
        "uq_obligation_clinical_case", "duplicate_obligations", ["pause_id", "clinical_case_id"]
    )
    op.drop_constraint("ck_duplicate_obligation_level", "duplicate_obligations", type_="check")
    op.create_check_constraint(
        "ck_duplicate_obligation_level",
        "duplicate_obligations",
        "num_nonnulls(article_candidate_id, case_candidate_id, clinical_case_id) = 1",
    )
    op.add_column("case_dedup_jobs", sa.Column("input_revision", sa.Text()))
    op.add_column("case_fields", sa.Column("correction_state", sa.Text()))
    op.add_column("case_fields", sa.Column("operator_passage", JSONB()))
    op.create_check_constraint(
        "ck_case_field_correction_state",
        "case_fields",
        "correction_state IN ('inherit', 'set', 'cleared', 'unknown', 'not_applicable')",
    )
    op.create_table(
        "case_revisions",
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("cases.id"), primary_key=True),
        sa.Column("version", sa.BigInteger(), primary_key=True),
        sa.Column("schema_version", sa.Text(), nullable=False),
        sa.Column("snapshot", JSONB(), nullable=False),
        sa.Column("actor_role", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("version > 0", name="ck_case_revision_positive"),
    )
    op.execute("""
        CREATE FUNCTION case_revisions_block_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'case_revisions is append-only: % is not allowed', TG_OP
                USING ERRCODE = 'restrict_violation';
        END $$;
    """)
    op.execute(
        "CREATE TRIGGER case_revisions_no_change BEFORE UPDATE OR DELETE ON case_revisions "
        "FOR EACH ROW EXECUTE FUNCTION case_revisions_block_change()"
    )
    op.execute(
        "CREATE TRIGGER case_revisions_no_truncate BEFORE TRUNCATE ON case_revisions "
        "FOR EACH STATEMENT EXECUTE FUNCTION case_revisions_block_change()"
    )
    op.create_table(
        "case_draft_requests",
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("cases.id"), primary_key=True),
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("actor_role", sa.Text(), nullable=False),
        sa.Column("request_hash", sa.Text(), nullable=False),
        sa.Column("response", JSONB(), nullable=False),
    )
    op.create_table(
        "clinical_decisions",
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("cases.id"), primary_key=True),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("previous_status", sa.Text(), nullable=False),
        sa.Column("actor_role", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("request_hash", sa.Text(), nullable=False),
        sa.Column("facts", JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "outcome IN ('approved', 'excluded_rejected')", name="ck_clinical_outcome"
        ),
        sa.ForeignKeyConstraint(
            ["case_id", "version"], ["case_revisions.case_id", "case_revisions.version"]
        ),
    )
    op.execute(
        "CREATE TRIGGER clinical_decisions_no_change BEFORE UPDATE OR DELETE ON clinical_decisions "
        "FOR EACH ROW EXECUTE FUNCTION case_revisions_block_change()"
    )
    op.execute(
        "CREATE TRIGGER clinical_decisions_no_truncate BEFORE TRUNCATE ON clinical_decisions "
        "FOR EACH STATEMENT EXECUTE FUNCTION case_revisions_block_change()"
    )
    op.create_table(
        "case_reports",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "case_id", sa.BigInteger(), sa.ForeignKey("clinical_decisions.case_id"), nullable=False
        ),
        sa.Column("version", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.Column("template_version", sa.Text(), nullable=False),
        sa.Column("template_digest", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("lease", sa.Text()),
        sa.Column(
            "available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("generated_at", sa.DateTime(timezone=True)),
        sa.Column("storage_key", sa.Text()),
        sa.Column("sha256", sa.Text()),
        sa.Column("size", sa.BigInteger()),
        sa.Column("diagnostic", sa.Text()),
        sa.UniqueConstraint("case_id", "version", name="uq_case_report_version"),
    )


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM case_fields WHERE "
            "correction_state IS NOT NULL OR operator_passage IS NOT NULL) "
            "OR EXISTS (SELECT 1 FROM case_revisions) "
            "OR EXISTS (SELECT 1 FROM case_draft_requests) "
            "OR EXISTS (SELECT 1 FROM clinical_decisions) "
            "OR EXISTS (SELECT 1 FROM duplicate_pauses WHERE kind = 'clinical')"
        )
    ):
        raise RuntimeError("Clinical revisions or explicit corrections exist: refusing downgrade")
    op.drop_table("case_reports")
    op.drop_table("clinical_decisions")
    op.drop_table("case_draft_requests")
    op.drop_table("case_revisions")
    op.execute("DROP FUNCTION case_revisions_block_change()")
    op.drop_constraint("ck_case_field_correction_state", "case_fields", type_="check")
    op.drop_column("case_fields", "operator_passage")
    op.drop_column("case_fields", "correction_state")
    op.drop_column("case_dedup_jobs", "input_revision")
    op.drop_column("cases", "synthetic_fixture")
    op.drop_constraint("ck_duplicate_obligation_level", "duplicate_obligations", type_="check")
    op.drop_column("duplicate_obligations", "clinical_case_id")
    op.create_check_constraint(
        "ck_duplicate_obligation_level",
        "duplicate_obligations",
        "(article_candidate_id IS NULL) <> (case_candidate_id IS NULL)",
    )
    op.drop_index("uq_duplicate_pause_active", table_name="duplicate_pauses")
    op.drop_column("duplicate_pauses", "kind")
    op.create_index(
        "uq_duplicate_pause_active",
        "duplicate_pauses",
        ["article_id"],
        unique=True,
        postgresql_where=sa.text("completed_at IS NULL"),
    )
