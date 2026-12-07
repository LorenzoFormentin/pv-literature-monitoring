"""Store case comparison work and versioned duplicate evidence."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def target(name, table, **kwargs):
    return sa.Column(name, sa.BigInteger(), sa.ForeignKey(f"{table}.id"), **kwargs)


def identifier():
    return sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True)


def timestamp(name, *, default=False):
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=not default,
        server_default=sa.func.now() if default else None,
    )


def work_columns(outcome):
    return (
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        timestamp("available_at", default=True),
        timestamp("completed_at"),
        sa.Column("lease", sa.Text()),
        sa.Column("outcome", sa.Text(), nullable=False, server_default=outcome),
    )


def upgrade():
    op.create_table(
        "case_dedup_jobs",
        target("case_id", "cases", primary_key=True),
        target("search_run_id", "search_runs"),
        sa.Column("revision", sa.Text()),
        sa.Column("policy_hash", sa.Text()),
        sa.Column("coverage", JSONB()),
        sa.Column(
            "pending_case_ids", sa.ARRAY(sa.BigInteger()), nullable=False, server_default="{}"
        ),
        *work_columns("deferred"),
    )
    op.create_table(
        "case_duplicate_candidates",
        identifier(),
        target("case_low_id", "cases", nullable=False),
        target("case_high_id", "cases", nullable=False),
        target("origin_case_id", "cases", nullable=False),
        target("search_run_id", "search_runs"),
        timestamp("created_at", default=True),
        sa.CheckConstraint("case_low_id < case_high_id", name="ck_duplicate_case_order"),
        sa.CheckConstraint(
            "origin_case_id IN (case_low_id, case_high_id)", name="ck_duplicate_case_origin"
        ),
        sa.UniqueConstraint("case_low_id", "case_high_id", name="uq_duplicate_cases"),
    )
    op.create_table(
        "case_duplicate_evidence",
        identifier(),
        target("candidate_id", "case_duplicate_candidates", nullable=False),
        sa.Column("fingerprint", sa.Text(), nullable=False),
        target("origin_case_id", "cases", nullable=False),
        target("search_run_id", "search_runs"),
        timestamp("created_at", default=True),
        sa.Column("details", JSONB(), nullable=False),
        sa.UniqueConstraint("candidate_id", "fingerprint", name="uq_case_duplicate_evidence"),
    )
    op.create_table(
        "case_duplicate_explanations",
        identifier(),
        target("evidence_id", "case_duplicate_evidence", nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text()),
        sa.Column("metadata_details", JSONB()),
        *work_columns("pending"),
        sa.UniqueConstraint("evidence_id", "prompt_version", name="uq_case_duplicate_explanation"),
    )
    for table, field in (
        ("case_dedup_jobs", "available_at"),
        ("case_duplicate_candidates", "case_high_id"),
        ("case_duplicate_explanations", "available_at"),
    ):
        op.create_index(f"ix_{table}_{field}", table, [field])
    op.execute(
        """
        CREATE FUNCTION reject_case_duplicate_evidence_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Case duplicate evidence is immutable';
        END;
        $$;
        CREATE TRIGGER case_duplicate_evidence_immutable
        BEFORE UPDATE OR DELETE ON case_duplicate_evidence
        FOR EACH ROW EXECUTE FUNCTION reject_case_duplicate_evidence_change();
        CREATE TRIGGER case_duplicate_evidence_no_truncate
        BEFORE TRUNCATE ON case_duplicate_evidence
        FOR EACH STATEMENT EXECUTE FUNCTION reject_case_duplicate_evidence_change();
        """
    )


def downgrade():
    op.drop_table("case_duplicate_explanations")
    op.drop_table("case_duplicate_evidence")
    op.execute("DROP FUNCTION reject_case_duplicate_evidence_change()")
    op.drop_table("case_duplicate_candidates")
    op.drop_table("case_dedup_jobs")
