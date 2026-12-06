"""Results of llm_screening (plan 7.1, ticket T15)."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "screening_results",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "article_id", sa.BigInteger, sa.ForeignKey("articles.id"), nullable=False, index=True
        ),
        sa.Column("search_run_id", sa.BigInteger, sa.ForeignKey("search_runs.id"), index=True),
        sa.Column("decision", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("excluded_by", sa.ARRAY(sa.Text), nullable=False, server_default="{}"),
        sa.Column("passages", JSONB, nullable=False, server_default="[]"),
        sa.Column("criteria_version", sa.Text, nullable=False),
        sa.Column("prompt_version", sa.Text, nullable=False),
        sa.Column("model", sa.Text, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "decision IN ('relevant', 'not_relevant', 'excluded')", name="ck_screening_decision"
        ),
        sa.CheckConstraint("btrim(reason) <> ''", name="ck_screening_reason"),
    )


def downgrade() -> None:
    op.drop_table("screening_results")
