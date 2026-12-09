"""Add the technical support ticket and durable delivery queue."""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

TIME = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "support_tickets",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("subject", sa.String(120), nullable=False),
        sa.Column("page", sa.Text(), nullable=False),
        sa.Column("description", sa.String(2000), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("message_id", sa.Text(), nullable=False),
        sa.Column("created_at", TIME, nullable=False),
        sa.Column("updated_at", TIME, nullable=False),
        sa.Column("next_attempt_at", TIME, nullable=False),
        sa.Column("lease_until", TIME, nullable=True),
        sa.Column("attempt_token", sa.Uuid(), nullable=True),
        sa.Column("smtp_accepted_at", TIME, nullable=True),
        sa.Column("diagnostic", sa.Text(), nullable=True),
        sa.CheckConstraint("role IN ('user', 'superadmin')", name="ck_support_tickets_role"),
        sa.CheckConstraint(
            "state IN ('pending', 'sending', 'smtp_accepted', 'failed', 'uncertain')",
            name="ck_support_tickets_state",
        ),
        sa.CheckConstraint("attempts BETWEEN 0 AND 3", name="ck_support_tickets_attempts"),
        sa.CheckConstraint(
            "(state = 'sending' AND lease_until IS NOT NULL AND attempt_token IS NOT NULL) "
            "OR (state <> 'sending' AND lease_until IS NULL AND attempt_token IS NULL)",
            name="ck_support_tickets_lease",
        ),
        sa.CheckConstraint(
            "(state = 'smtp_accepted') = (smtp_accepted_at IS NOT NULL)",
            name="ck_support_tickets_accepted",
        ),
        sa.UniqueConstraint("role", "idempotency_key", name="uq_support_tickets_role_key"),
    )
    op.create_index("ix_support_tickets_role_created", "support_tickets", ["role", "created_at"])
    op.create_index(
        "ix_support_tickets_state_next", "support_tickets", ["state", "next_attempt_at"]
    )


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text("LOCK TABLE support_tickets IN ACCESS EXCLUSIVE MODE"))
    if connection.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM support_tickets)")):
        raise RuntimeError("support_tickets contains acquired requests")
    op.drop_table("support_tickets")
