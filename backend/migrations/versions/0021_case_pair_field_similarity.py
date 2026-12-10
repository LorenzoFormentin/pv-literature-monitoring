"""Field similarity of case duplicate pairs (T32, ADR 0032)

Information for the operator, written once when a pair is created: detection, weighted score and
decisions do not use it. Existing pairs keep null in all three columns.

Revision ID: 0021
Revises: 0020
"""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

TABLE = "case_duplicate_candidates"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("field_similarity", sa.Float(), nullable=True))
    op.add_column(TABLE, sa.Column("fields_compared", sa.Integer(), nullable=True))
    op.add_column(TABLE, sa.Column("fields_total", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_case_pair_field_similarity",
        TABLE,
        "(field_similarity IS NULL"
        " OR (field_similarity >= 0 AND field_similarity <= 1 AND fields_compared > 0))"
        " AND (fields_compared IS NULL"
        " OR (fields_compared >= 0 AND fields_total >= fields_compared))",
    )


def downgrade() -> None:
    op.drop_constraint("ck_case_pair_field_similarity", TABLE)
    for column in ("fields_total", "fields_compared", "field_similarity"):
        op.drop_column(TABLE, column)
