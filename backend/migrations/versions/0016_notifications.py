"""Persist notification facts, deliveries, work and case observations."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

_TIME = sa.DateTime(timezone=True)
_NOW = sa.text("clock_timestamp()")
_EMPTY = sa.text("'{}'::jsonb")


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False, unique=True),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("occurred_at", _TIME, nullable=False),
        sa.Column("published_at", _TIME, nullable=False, server_default=_NOW),
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("cases.id")),
        sa.Column(
            "article_candidate_id", sa.BigInteger(), sa.ForeignKey("duplicate_candidates.id")
        ),
        sa.Column(
            "case_candidate_id", sa.BigInteger(), sa.ForeignKey("case_duplicate_candidates.id")
        ),
        sa.Column("report_id", sa.BigInteger(), sa.ForeignKey("case_reports.id")),
        sa.Column("run_id", sa.BigInteger(), sa.ForeignKey("search_runs.id")),
        sa.Column("details", JSONB(), nullable=False, server_default=_EMPTY),
    )
    op.create_table(
        "notification_deliveries",
        sa.Column(
            "notification_id", sa.BigInteger(), sa.ForeignKey("notifications.id"), primary_key=True
        ),
        sa.Column("role", sa.Text(), primary_key=True),
        sa.Column("published_at", _TIME, nullable=False),
        sa.Column("read_at", _TIME),
        sa.CheckConstraint("role IN ('user', 'superadmin')", name="ck_notification_delivery_role"),
    )
    op.create_index(
        "ix_notification_deliveries_feed",
        "notification_deliveries",
        ["role", "published_at", "notification_id"],
    )
    op.create_index(
        "ix_notification_deliveries_unread",
        "notification_deliveries",
        ["role"],
        postgresql_where=sa.text("read_at IS NULL"),
    )
    op.create_table(
        "notification_work",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("entity_id", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", _TIME, nullable=False, server_default=_NOW),
        sa.Column("available_at", _TIME, nullable=False, server_default=_NOW),
        sa.Column("attempts", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("diagnostic", sa.Text()),
        sa.Column("completed_at", _TIME),
        sa.Column("exhausted_at", _TIME),
        sa.Column("cursor", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("details", JSONB(), nullable=False, server_default=_EMPTY),
    )
    op.create_index("ix_notification_work_entity", "notification_work", ["kind", "entity_id"])
    op.create_index(
        "ix_notification_work_ready",
        "notification_work",
        ["available_at", "id"],
        postgresql_where=sa.text("completed_at IS NULL AND exhausted_at IS NULL"),
    )
    op.create_table(
        "notification_case_state",
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("cases.id"), primary_key=True),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("new_case", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("initial_sent", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("generation", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("observed_at", _TIME, nullable=False, server_default=_NOW),
    )


def downgrade() -> None:
    connection = op.get_bind()
    tables = (
        "notification_case_state",
        "notification_work",
        "notification_deliveries",
        "notifications",
    )
    for table in tables:
        if connection.scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {table})")):
            raise RuntimeError("T25 data exists: refusing downgrade")
    if connection.scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM app_settings WHERE key = 'notifications_activation_v1')"
        )
    ):
        raise RuntimeError("T25 activation exists: refusing downgrade")
    for table in tables:
        op.drop_table(table)
