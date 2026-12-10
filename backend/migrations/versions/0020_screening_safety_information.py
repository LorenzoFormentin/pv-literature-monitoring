"""screening decision "safety_information" (ADR 0029)

Revision ID: 0020
Revises: 0019
"""

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_screening_decision", "screening_results")
    op.create_check_constraint(
        "ck_screening_decision",
        "screening_results",
        "decision IN ('relevant', 'not_relevant', 'excluded', 'safety_information')",
    )


def downgrade() -> None:
    # Stored judgements keep their meaning: no case for a monitored product.
    op.execute(
        "UPDATE screening_results SET decision = 'not_relevant' "
        "WHERE decision = 'safety_information'"
    )
    op.drop_constraint("ck_screening_decision", "screening_results")
    op.create_check_constraint(
        "ck_screening_decision",
        "screening_results",
        "decision IN ('relevant', 'not_relevant', 'excluded')",
    )
