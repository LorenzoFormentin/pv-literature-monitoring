"""Store article deduplication keys, candidates and deferred comparisons."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from app.article_keys_v1 import doi_key, sha256_key, title_key

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    keys = ("doi_key", "title_key", "sha256_key")
    for key in keys:
        op.add_column(
            "articles", sa.Column(key, sa.String(64) if key == "sha256_key" else sa.Text())
        )
    db = op.get_bind()
    last_id = 0
    while rows := db.execute(
        sa.text("SELECT id, doi, title, sha256 FROM articles WHERE id > :id ORDER BY id LIMIT 500"),
        {"id": last_id},
    ).all():
        db.execute(
            sa.text(
                "UPDATE articles SET doi_key=:doi, title_key=:title, sha256_key=:sha WHERE id=:id"
            ),
            [
                {
                    "id": row.id,
                    "doi": doi_key(row.doi),
                    "title": title_key(row.title),
                    "sha": sha256_key(row.sha256),
                }
                for row in rows
            ],
        )
        last_id = rows[-1].id
    for key in keys:
        expression = key if key == "sha256_key" else sa.text(f"md5({key})")
        op.create_index(f"ix_articles_{key}", "articles", [expression])
    op.add_column("indexing_jobs", sa.Column("vector_profile", JSONB()))
    op.create_table(
        "duplicate_candidates",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("article_low_id", sa.BigInteger(), sa.ForeignKey("articles.id"), nullable=False),
        sa.Column("article_high_id", sa.BigInteger(), sa.ForeignKey("articles.id"), nullable=False),
        sa.Column(
            "origin_article_id", sa.BigInteger(), sa.ForeignKey("articles.id"), nullable=False
        ),
        sa.Column("search_run_id", sa.BigInteger(), sa.ForeignKey("search_runs.id")),
        sa.Column("evidence", JSONB(), nullable=False),
        sa.CheckConstraint("article_low_id < article_high_id", name="ck_duplicate_article_order"),
        sa.UniqueConstraint("article_low_id", "article_high_id", name="uq_duplicate_articles"),
    )
    op.create_index(
        "ix_duplicate_candidates_article_high_id", "duplicate_candidates", ["article_high_id"]
    )
    op.create_table(
        "article_dedup_jobs",
        sa.Column("article_id", sa.BigInteger(), sa.ForeignKey("articles.id"), primary_key=True),
        sa.Column("search_run_id", sa.BigInteger(), sa.ForeignKey("search_runs.id")),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("policy_hash", sa.Text()),
        sa.Column("deferred_modes", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_index("ix_article_dedup_jobs_available_at", "article_dedup_jobs", ["available_at"])


def downgrade() -> None:
    op.drop_table("article_dedup_jobs")
    op.drop_table("duplicate_candidates")
    op.drop_column("indexing_jobs", "vector_profile")
    for key in ("sha256_key", "title_key", "doi_key"):
        op.drop_index(f"ix_articles_{key}", table_name="articles")
        op.drop_column("articles", key)
