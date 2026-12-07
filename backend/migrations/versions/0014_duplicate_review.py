"""Persist duplicate decisions and recoverable graph pauses."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def identifier():
    return sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True)


def reference(name, table, *, nullable=True, index=False):
    return sa.Column(
        name, sa.BigInteger(), sa.ForeignKey(f"{table}.id"), nullable=nullable, index=index
    )


def timestamp(name, *, stamp=False, index=False):
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=not stamp,
        index=index,
        server_default=sa.func.clock_timestamp() if stamp else None,
    )


def upgrade() -> None:
    op.add_column("duplicate_candidates", timestamp("created_at"))
    op.create_table(
        "article_graph_executions",
        sa.Column("article_id", sa.BigInteger(), autoincrement=False, primary_key=True),
        sa.Column("search_run_id", sa.BigInteger(), nullable=False),
        sa.Column("backend_pid", sa.Integer(), nullable=False),
        sa.Column("backend_start", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "duplicate_decisions",
        identifier(),
        reference("article_candidate_id", "duplicate_candidates"),
        reference("case_candidate_id", "case_duplicate_candidates"),
        sa.Column("cycle", sa.BigInteger(), nullable=False),
        *[
            sa.Column(name, sa.Text(), nullable=False)
            for name in (
                "outcome",
                "justification",
                "actor_role",
                "provenance",
                "request_hash",
                "review_version",
                "rule_version",
            )
        ],
        sa.Column("idempotency_key", sa.Text(), nullable=False, unique=True),
        sa.Column("manifest", JSONB(), nullable=False),
        reference("excluded_case_id", "cases", index=True),
        reference("retained_case_id", "cases", index=True),
        sa.Column("transition", JSONB()),
        timestamp("created_at", stamp=True),
        sa.CheckConstraint(
            "(article_candidate_id IS NULL) <> (case_candidate_id IS NULL)",
            name="ck_duplicate_decision_level",
        ),
        sa.CheckConstraint(
            "outcome IN ('confirmed', 'dismissed') AND length(btrim(justification)) "
            "BETWEEN 1 AND 2000 AND cycle > 0 AND actor_role IN ('user', 'superadmin')",
            name="ck_duplicate_decision_values",
        ),
        sa.CheckConstraint(
            "CASE WHEN case_candidate_id IS NOT NULL AND outcome = 'confirmed' "
            "THEN excluded_case_id IS NOT NULL AND retained_case_id IS NOT NULL "
            "AND excluded_case_id <> retained_case_id AND transition IS NOT NULL "
            "ELSE excluded_case_id IS NULL AND retained_case_id IS NULL AND transition IS NULL END",
            name="ck_duplicate_decision_transition",
        ),
        sa.UniqueConstraint("article_candidate_id", "cycle", name="uq_duplicate_decision_article"),
        sa.UniqueConstraint("case_candidate_id", "cycle", name="uq_duplicate_decision_case"),
    )
    for event, suffix in (("UPDATE OR DELETE", "change"), ("TRUNCATE", "truncate")):
        scope = "ROW" if suffix == "change" else "STATEMENT"
        op.execute(
            f"CREATE TRIGGER duplicate_decisions_no_{suffix} BEFORE {event} ON duplicate_decisions "
            f"FOR EACH {scope} EXECUTE FUNCTION audit_events_block()"
        )
    op.create_table(
        "duplicate_pauses",
        identifier(),
        reference("article_id", "articles", nullable=False, index=True),
        reference("search_run_id", "search_runs", nullable=False, index=True),
        timestamp("created_at", stamp=True),
        timestamp("completed_at"),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("interrupt_id", sa.Text()),
        sa.Column("checkpoint_id", sa.Text()),
        timestamp("available_at", index=True),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("lease", sa.Text()),
        sa.Column("diagnostic", sa.Text()),
    )
    op.create_index(
        "uq_duplicate_pause_active",
        "duplicate_pauses",
        ["article_id"],
        unique=True,
        postgresql_where=sa.text("completed_at IS NULL"),
    )
    op.create_table(
        "duplicate_obligations",
        identifier(),
        reference("pause_id", "duplicate_pauses", nullable=False, index=True),
        reference("article_candidate_id", "duplicate_candidates", index=True),
        reference("case_candidate_id", "case_duplicate_candidates", index=True),
        sa.Column("cycle", sa.BigInteger(), nullable=False),
        sa.Column("resolution", sa.Text()),
        sa.CheckConstraint(
            "(article_candidate_id IS NULL) <> (case_candidate_id IS NULL)",
            name="ck_duplicate_obligation_level",
        ),
        sa.UniqueConstraint("pause_id", "article_candidate_id", name="uq_obligation_article"),
        sa.UniqueConstraint("pause_id", "case_candidate_id", name="uq_obligation_case"),
    )


def downgrade() -> None:
    db = op.get_bind()
    if db.scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM duplicate_decisions) OR "
            "EXISTS (SELECT 1 FROM duplicate_pauses)"
        )
    ):
        raise RuntimeError("T23 history or checkpoints exist: refusing downgrade")
    op.drop_table("duplicate_obligations")
    op.drop_table("duplicate_pauses")
    op.drop_table("duplicate_decisions")
    op.drop_table("article_graph_executions")
    op.drop_column("duplicate_candidates", "created_at")
