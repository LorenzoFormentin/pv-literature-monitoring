"""One source and one product per name, ignoring case and extra whitespace (ticket T11)."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

INDEXES = (
    ("uq_sources_name_normalized", "sources", "name"),
    ("uq_products_active_ingredient_normalized", "products", "active_ingredient"),
)


def upgrade() -> None:
    # Same rule as the journal names (migration 0003).
    for index, table, column in INDEXES:
        clean = rf"lower(btrim(regexp_replace({column}, '\s+', ' ', 'g')))"
        op.create_index(index, table, [sa.text(clean)], unique=True)


def downgrade() -> None:
    for index, table, _ in INDEXES:
        op.drop_index(index, table)
