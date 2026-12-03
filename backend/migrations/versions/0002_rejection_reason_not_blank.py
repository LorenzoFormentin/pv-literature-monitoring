"""Reject rejection reasons made only of whitespace (spaces, tabs, newlines)."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _replace(condition: str) -> None:
    op.drop_constraint("ck_cases_rejection_reason", "cases", type_="check")
    op.create_check_constraint(
        "ck_cases_rejection_reason", "cases", f"status <> 'excluded_rejected' OR {condition}"
    )


def upgrade() -> None:
    _replace(r"COALESCE(rejection_reason ~ '\S', false)")


def downgrade() -> None:
    _replace("NULLIF(btrim(rejection_reason), '') IS NOT NULL")
