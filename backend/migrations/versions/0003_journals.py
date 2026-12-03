"""Make the journal an entity of its own (plan 7.1, v1.2)."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def _clean(column: str) -> str:
    return rf"btrim(regexp_replace({column}, '\s+', ' ', 'g'))"


def upgrade() -> None:
    op.create_table(
        "journals",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.CheckConstraint(r"name ~ '\S'", name="ck_journals_name"),
    )
    # One journal per name, ignoring case and extra whitespace.
    op.create_index(
        "uq_journals_name", "journals", [sa.text(f"lower({_clean('name')})")], unique=True
    )
    op.add_column("articles", sa.Column("journal_id", sa.BigInteger, sa.ForeignKey("journals.id")))
    op.create_index("ix_articles_journal_id", "articles", ["journal_id"])
    op.execute(f"""
        INSERT INTO journals (name)
        SELECT DISTINCT ON (lower({_clean("journal")})) {_clean("journal")}
        FROM articles WHERE journal ~ '\\S'
        ORDER BY lower({_clean("journal")}), id
    """)
    op.execute(f"""
        UPDATE articles SET journal_id = journals.id FROM journals
        WHERE lower({_clean("articles.journal")}) = lower({_clean("journals.name")})
    """)
    op.drop_column("articles", "journal")


def downgrade() -> None:
    op.add_column("articles", sa.Column("journal", sa.Text))
    op.execute(
        "UPDATE articles SET journal = journals.name FROM journals "
        "WHERE journals.id = articles.journal_id"
    )
    op.drop_column("articles", "journal_id")
    op.drop_table("journals")
