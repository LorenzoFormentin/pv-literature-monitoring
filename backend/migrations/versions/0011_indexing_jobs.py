"""Store optional article abstracts and durable vector indexing work."""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("abstract", sa.Text()))
    op.create_table(
        "indexing_jobs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "article_id",
            sa.BigInteger(),
            sa.ForeignKey("articles.id", ondelete="CASCADE"),
            unique=True,
        ),
        sa.Column(
            "case_id", sa.BigInteger(), sa.ForeignKey("cases.id", ondelete="CASCADE"), unique=True
        ),
        sa.Column(
            "search_run_id", sa.BigInteger(), sa.ForeignKey("search_runs.id", ondelete="SET NULL")
        ),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "available_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.CheckConstraint(
            "(article_id IS NULL) <> (case_id IS NULL)", name="ck_indexing_job_target"
        ),
    )
    op.create_index(
        "ix_indexing_jobs_due",
        "indexing_jobs",
        ["available_at", "id"],
        postgresql_where=sa.text("completed_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_table("indexing_jobs")
    op.drop_column("articles", "abstract")
