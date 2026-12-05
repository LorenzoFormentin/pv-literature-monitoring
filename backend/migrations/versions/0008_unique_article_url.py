"""One article per source and URL, so a search never registers the same page twice (T14)."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    duplicates = (
        op.get_bind()
        .execute(
            sa.text("""
                SELECT string_agg(id::text, ', ' ORDER BY id) FROM articles
                WHERE url IS NOT NULL
                GROUP BY source_id, url HAVING count(*) > 1
                LIMIT 5
            """)
        )
        .scalars()
        .all()
    )
    if duplicates:
        raise RuntimeError(
            "Cannot make the article URL unique per source: some articles share it "
            f"(ids: {'; '.join(duplicates)}). Nothing was changed or deleted; "
            "decide which rows to keep, then run the migrations again."
        )
    op.create_index("uq_articles_source_url", "articles", ["source_id", "url"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_articles_source_url", "articles")
