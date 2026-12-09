"""Three seriousness levels (ADR 0027); the priority is no longer a stored decision.

serious -> other_serious and non_serious -> not_serious in `cases` and in the stored field values.
The seriousness and its criterion become proposals of the model derived from the reported term,
so they need no passage of their own. `cases.priority` stays as an unused legacy column.
Saved clinical sheets (`case_revisions`) are append-only and keep the old words; only synthetic
data existed when this was written.
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

NEW = ("fatal_life_threatening", "other_serious", "not_serious")
OLD = ("serious", "non_serious")


def _rename_values(mapping: dict[str, str]) -> None:
    conn = op.get_bind()
    for old, new in mapping.items():
        conn.execute(
            sa.text("UPDATE cases SET seriousness = :new WHERE seriousness = :old"),
            {"old": old, "new": new},
        )
        for column in ("ai_value", "operator_value"):
            conn.execute(
                sa.text(
                    f"UPDATE case_fields SET {column} = to_jsonb(CAST(:new AS text)) "
                    "WHERE field_id = (SELECT id FROM case_schema WHERE field_key = 'seriousness') "
                    f"AND {column} = to_jsonb(CAST(:old AS text))"
                ),
                {"old": old, "new": new},
            )


def _set_definition(values: tuple[str, ...], derived: bool) -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "UPDATE case_schema SET definition = (definition - 'derived_from') || "
            "jsonb_build_object('values', CAST(:values AS jsonb)) || CAST(:derived AS jsonb) "
            "WHERE field_key = 'seriousness'"
        ),
        {
            "values": json.dumps(list(values)),
            "derived": '{"derived_from": "reported_term"}' if derived else "{}",
        },
    )
    conn.execute(
        sa.text(
            "UPDATE case_schema SET definition = (definition - 'derived_from') || "
            "CAST(:derived AS jsonb) WHERE field_key = 'seriousness_criterion'"
        ),
        {"derived": '{"derived_from": "reported_term"}' if derived else "{}"},
    )


def upgrade() -> None:
    op.drop_constraint("ck_cases_seriousness", "cases")
    _rename_values({"serious": "other_serious", "non_serious": "not_serious"})
    op.create_check_constraint(
        "ck_cases_seriousness", "cases", "seriousness IN ('" + "', '".join(NEW) + "')"
    )
    _set_definition(NEW, derived=True)


def downgrade() -> None:
    op.drop_constraint("ck_cases_seriousness", "cases")
    _rename_values(
        {
            "fatal_life_threatening": "serious",
            "other_serious": "serious",
            "not_serious": "non_serious",
        }
    )
    op.create_check_constraint(
        "ck_cases_seriousness", "cases", "seriousness IN ('" + "', '".join(OLD) + "')"
    )
    _set_definition(OLD, derived=False)
