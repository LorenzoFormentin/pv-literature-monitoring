"""Create the initial application tables."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Keep migration bookkeeping writable only by its owner, including on existing DEV volumes.
    op.execute("REVOKE ALL ON alembic_version FROM PUBLIC")
    op.execute("""
        DO $$
        DECLARE grantee_name text;
        BEGIN
            FOR grantee_name IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'public' AND table_name = 'alembic_version'
                  AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE ALL ON public.alembic_version FROM %I', grantee_name);
            END LOOP;
        END $$;
    """)
    # TODO(info-mancante): Populate source URLs once confirmed.
    op.create_table(
        "sources",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text, nullable=False, unique=True),
        sa.Column("url", sa.Text),
        sa.Column("source_type", sa.Text),
        sa.Column("access_type", sa.Text),
        sa.Column("adapter", sa.Text),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("last_checked_at", sa.DateTime(timezone=True)),
        sa.Column("last_check_result", sa.Text),
    )
    op.create_table(
        "products",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("active_ingredient", sa.Text, nullable=False, unique=True),
        sa.Column("brand_names", sa.ARRAY(sa.Text), nullable=False, server_default="{}"),
        sa.Column("synonyms", sa.ARRAY(sa.Text), nullable=False, server_default="{}"),
    )
    op.create_table(
        "search_runs",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("trigger", sa.Text, nullable=False),
        sa.Column("requested_by", sa.Text),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("source_ids", sa.ARRAY(sa.BigInteger), nullable=False, server_default="{}"),
        sa.Column("counts", JSONB),
        sa.Column("outcome", sa.Text),
        sa.CheckConstraint("trigger IN ('scheduled', 'manual')", name="ck_search_runs_trigger"),
    )
    op.create_table(
        "articles",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "source_id", sa.BigInteger, sa.ForeignKey("sources.id"), nullable=False, index=True
        ),
        sa.Column("search_run_id", sa.BigInteger, sa.ForeignKey("search_runs.id"), index=True),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("authors", sa.ARRAY(sa.Text)),
        sa.Column("journal", sa.Text),
        sa.Column("publication_year", sa.Integer),
        sa.Column("volume", sa.Text),
        sa.Column("pages", sa.Text),
        sa.Column("doi", sa.Text),
        sa.Column("url", sa.Text),
        sa.Column("publication_date", sa.Date),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sha256", sa.String(64)),
        sa.Column("storage_path", sa.Text),
        sa.Column("status", sa.Text, nullable=False),
    )
    # TODO(info-mancante): Populate field definitions once the case form is confirmed.
    op.create_table(
        "case_schema",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("field_key", sa.Text, nullable=False, unique=True),
        sa.Column("definition", JSONB, nullable=False),
    )
    op.create_table(
        "cases",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "article_id", sa.BigInteger, sa.ForeignKey("articles.id"), nullable=False, index=True
        ),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="to_be_reviewed"),
        sa.Column("seriousness", sa.Text),
        sa.Column("seriousness_criterion", sa.Text),
        sa.Column("priority", sa.Text),
        sa.Column("day_zero", sa.Date, nullable=False),
        sa.Column("rejection_reason", sa.Text),
        sa.CheckConstraint(
            "type IN ('possible_adverse_case', 'possible_duplicate')", name="ck_cases_type"
        ),
        sa.CheckConstraint(
            "status IN ('to_be_reviewed', 'in_progress', 'approved', "
            "'excluded_rejected', 'excluded_duplicate')",
            name="ck_cases_status",
        ),
        sa.CheckConstraint(
            "status <> 'excluded_rejected' OR NULLIF(btrim(rejection_reason), '') IS NOT NULL",
            name="ck_cases_rejection_reason",
        ),
        sa.CheckConstraint(
            "seriousness IN ('serious', 'non_serious')", name="ck_cases_seriousness"
        ),
        sa.CheckConstraint("priority IN ('high', 'medium', 'low')", name="ck_cases_priority"),
    )
    op.create_table(
        "case_fields",
        sa.Column("case_id", sa.BigInteger, sa.ForeignKey("cases.id"), primary_key=True),
        sa.Column(
            "field_id", sa.BigInteger, sa.ForeignKey("case_schema.id"), primary_key=True, index=True
        ),
        sa.Column("ai_value", JSONB),
        sa.Column("operator_value", JSONB),
        sa.Column("passage", JSONB),
        sa.Column("model", sa.Text),
        sa.Column("prompt_version", sa.Text),
    )
    op.create_table(
        "app_settings",
        sa.Column("key", sa.Text, primary_key=True),
        sa.Column("value", JSONB, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("app_settings")
    op.drop_table("case_fields")
    op.drop_table("cases")
    op.drop_table("case_schema")
    op.drop_table("articles")
    op.drop_table("search_runs")
    op.drop_table("products")
    op.drop_table("sources")
