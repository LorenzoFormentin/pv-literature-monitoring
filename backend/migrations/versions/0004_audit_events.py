"""Append-only audit trail (plan 6.1 and 7.2, ticket T05)."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Target of the composite foreign key: a case event must name the article of that case.
    op.create_unique_constraint("uq_cases_id_article_id", "cases", ["id", "article_id"])
    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.clock_timestamp(),
            index=True,
        ),
        sa.Column("actor_type", sa.Text, nullable=False),
        sa.Column("actor_role", sa.Text),
        sa.Column("action", sa.Text, nullable=False),
        sa.Column("entity_type", sa.Text, nullable=False),
        sa.Column("entity_id", sa.Text, nullable=False),
        sa.Column("case_id", sa.BigInteger, sa.ForeignKey("cases.id"), index=True),
        sa.Column("article_id", sa.BigInteger, sa.ForeignKey("articles.id"), index=True),
        sa.Column("search_run_id", sa.BigInteger, sa.ForeignKey("search_runs.id"), index=True),
        sa.Column("old_value", JSONB),
        sa.Column("new_value", JSONB),
        sa.Column("reason", sa.Text),
        sa.Column("agent_details", JSONB),
        sa.ForeignKeyConstraint(
            ["case_id", "article_id"],
            ["cases.id", "cases.article_id"],
            name="fk_audit_events_case_article",
        ),
        sa.CheckConstraint(
            "actor_type IN ('agent', 'user', 'system')", name="ck_audit_events_actor_type"
        ),
        sa.CheckConstraint(
            "CASE WHEN actor_type = 'user' "
            "THEN COALESCE(actor_role IN ('user', 'superadmin'), false) "
            "ELSE actor_role IS NULL END",
            name="ck_audit_events_actor_role",
        ),
        sa.CheckConstraint(
            "actor_type <> 'agent' OR search_run_id IS NOT NULL",
            name="ck_audit_events_agent_run",
        ),
        sa.CheckConstraint(
            "case_id IS NULL OR article_id IS NOT NULL", name="ck_audit_events_case_article"
        ),
    )
    op.create_index("ix_audit_events_entity", "audit_events", ["entity_type", "entity_id"])

    # First layer: the application role (and anyone but the owner) may only read and insert.
    op.execute("REVOKE ALL ON audit_events FROM PUBLIC")
    op.execute("""
        DO $$
        DECLARE grantee_name text;
        BEGIN
            FOR grantee_name IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'public' AND table_name = 'audit_events'
                  AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE ALL ON public.audit_events FROM %I', grantee_name);
                EXECUTE format('GRANT SELECT, INSERT ON public.audit_events TO %I', grantee_name);
            END LOOP;
        END $$;
    """)

    # Second layer: triggers that also stop the owner. The database sets the timestamp.
    op.execute("""
        CREATE FUNCTION audit_events_stamp() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            NEW.occurred_at := clock_timestamp();
            RETURN NEW;
        END $$;
    """)
    op.execute("""
        CREATE FUNCTION audit_events_block() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only: % is not allowed', TG_OP
                USING ERRCODE = 'restrict_violation';
        END $$;
    """)
    op.execute(
        "CREATE TRIGGER audit_events_stamp BEFORE INSERT ON audit_events "
        "FOR EACH ROW EXECUTE FUNCTION audit_events_stamp()"
    )
    op.execute(
        "CREATE TRIGGER audit_events_no_change BEFORE UPDATE OR DELETE ON audit_events "
        "FOR EACH ROW EXECUTE FUNCTION audit_events_block()"
    )
    op.execute(
        "CREATE TRIGGER audit_events_no_truncate BEFORE TRUNCATE ON audit_events "
        "FOR EACH STATEMENT EXECUTE FUNCTION audit_events_block()"
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT EXISTS (SELECT 1 FROM audit_events)")).scalar():
        raise RuntimeError("audit_events contains events: refusing to drop the audit trail")
    op.drop_table("audit_events")
    op.execute("DROP FUNCTION audit_events_stamp()")
    op.execute("DROP FUNCTION audit_events_block()")
    op.drop_constraint("uq_cases_id_article_id", "cases", type_="unique")
