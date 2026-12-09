"""Persist versioned activity export requests and immutable captures."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

_TIME = sa.DateTime(timezone=True)
_NOW = sa.text("clock_timestamp()")


def upgrade() -> None:
    op.create_table(
        "activity_exports",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("run_id", sa.BigInteger(), sa.ForeignKey("search_runs.id"), index=True),
        sa.Column("range_start", _TIME),
        sa.Column("range_end", _TIME),
        sa.Column("filters", JSONB(), nullable=False),
        sa.Column("scope_digest", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("projection_version", sa.Integer(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lease", sa.Text()),
        sa.Column("available_at", _TIME, nullable=False, server_default=_NOW),
        sa.Column("requested_at", _TIME, nullable=False, server_default=_NOW),
        sa.Column("failure_code", sa.Text()),
        sa.CheckConstraint("role IN ('user', 'superadmin')", name="ck_activity_exports_role"),
        sa.CheckConstraint(
            "(scope = 'run' AND run_id IS NOT NULL AND range_start IS NULL AND range_end IS NULL)"
            " OR (scope = 'date_range' AND run_id IS NULL AND range_start IS NOT NULL"
            " AND range_end IS NOT NULL AND range_start < range_end)",
            name="ck_activity_exports_scope",
        ),
        sa.CheckConstraint(
            "state IN ('pending', 'capturing', 'captured', 'failed')"
            " AND ((state = 'capturing') = (lease IS NOT NULL))"
            " AND ((state = 'failed') = (failure_code IS NOT NULL))"
            " AND attempts >= 0 AND version > 0 AND projection_version > 0",
            name="ck_activity_exports_state",
        ),
        sa.UniqueConstraint("role", "scope_digest", "version", name="uq_activity_exports_version"),
    )
    op.create_index(
        "ix_activity_exports_due",
        "activity_exports",
        ["available_at", "id"],
        postgresql_where=sa.text("state IN ('pending', 'capturing')"),
    )
    op.create_table(
        "activity_export_requests",
        sa.Column("role", sa.Text(), primary_key=True),
        sa.Column("request_key", sa.String(128), primary_key=True),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column(
            "export_id", sa.BigInteger(), sa.ForeignKey("activity_exports.id"), nullable=False
        ),
    )
    op.create_table(
        "activity_export_snapshots",
        sa.Column(
            "export_id", sa.BigInteger(), sa.ForeignKey("activity_exports.id"), primary_key=True
        ),
        sa.Column("captured_at", _TIME, nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("byte_count", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "row_count >= 0 AND byte_count > 0 AND jsonb_typeof(payload) = 'object'",
            name="ck_activity_export_snapshots_payload",
        ),
    )
    op.create_table(
        "activity_export_artifacts",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "snapshot_id",
            sa.BigInteger(),
            sa.ForeignKey("activity_export_snapshots.export_id"),
            nullable=False,
        ),
        sa.Column("format", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("renderer_version", sa.Integer(), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lease_until", _TIME),
        sa.Column("attempt_token", sa.Text()),
        sa.Column("available_at", _TIME, nullable=False, server_default=_NOW),
        sa.Column("storage_key", sa.Text(), unique=True),
        sa.Column("size", sa.BigInteger()),
        sa.Column("sha256", sa.String(64)),
        sa.Column("replaces_version", sa.Integer()),
        sa.UniqueConstraint(
            "snapshot_id", "format", "version", name="uq_activity_artifact_version"
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id", "format", "replaces_version"],
            [
                "activity_export_artifacts.snapshot_id",
                "activity_export_artifacts.format",
                "activity_export_artifacts.version",
            ],
            name="fk_activity_artifact_replaces",
        ),
        sa.CheckConstraint(
            "format IN ('word', 'json') AND version > 0 AND renderer_version > 0"
            " AND schema_version > 0 AND attempts >= 0"
            " AND (replaces_version IS NULL OR replaces_version < version)",
            name="ck_activity_artifact_version",
        ),
        sa.CheckConstraint(
            "state IN ('pending', 'generating', 'available', 'failed')"
            " AND ((state = 'generating') = (lease_until IS NOT NULL))"
            " AND ((state = 'generating') = (attempt_token IS NOT NULL))"
            " AND ((state = 'available') = (storage_key IS NOT NULL))"
            " AND ((state = 'available') = (size IS NOT NULL))"
            " AND ((state = 'available') = (sha256 IS NOT NULL))"
            " AND (size IS NULL OR size > 0)"
            " AND (sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$')",
            name="ck_activity_artifact_state",
        ),
    )
    op.create_index(
        "ix_activity_artifacts_due",
        "activity_export_artifacts",
        ["available_at", "id"],
        postgresql_where=sa.text("state IN ('pending', 'generating')"),
    )
    op.execute("REVOKE ALL ON activity_export_snapshots FROM PUBLIC")
    op.execute("""
        DO $$
        DECLARE target_role text;
        BEGIN
            FOR target_role IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'public' AND table_name = 'activity_export_snapshots'
                  AND grantee <> current_user
            LOOP
                EXECUTE format(
                    'REVOKE ALL ON public.activity_export_snapshots FROM %I', target_role
                );
                EXECUTE format(
                    'GRANT SELECT, INSERT ON public.activity_export_snapshots TO %I', target_role
                );
            END LOOP;
        END $$;
    """)
    op.execute("""
        CREATE FUNCTION activity_export_snapshot_block() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'activity export snapshot is immutable' USING ERRCODE = '23001';
        END $$;
    """)
    op.execute("""
        CREATE TRIGGER activity_export_snapshot_no_change
        BEFORE UPDATE OR DELETE ON activity_export_snapshots
        FOR EACH ROW EXECUTE FUNCTION activity_export_snapshot_block();
    """)
    op.execute("""
        CREATE TRIGGER activity_export_snapshot_no_truncate
        BEFORE TRUNCATE ON activity_export_snapshots
        FOR EACH STATEMENT EXECUTE FUNCTION activity_export_snapshot_block();
    """)


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM activity_exports)")):
        raise RuntimeError("activity_exports contains history: refusing to drop export data")
    op.drop_table("activity_export_artifacts")
    op.drop_table("activity_export_snapshots")
    op.execute("DROP FUNCTION activity_export_snapshot_block()")
    op.drop_table("activity_export_requests")
    op.drop_table("activity_exports")
