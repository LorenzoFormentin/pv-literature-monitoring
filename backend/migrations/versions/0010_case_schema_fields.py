"""Starting fields of the case form (plan 7.1, ticket T16).

They come from the Figma and frontend/src/mocks/caseSchema.ts, and all of them are placeholders.
TODO(info-mancante): the definitive fields are not defined. The article fields (title, authors, ...)
are not here: they are columns of `articles`.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

TODO = "TODO(info-mancante): definitive case fields not defined"
FIELDS = [
    # key, section, label, extra
    ("patient_age", "Patient", "Age", {}),
    ("patient_sex", "Patient", "Sex", {}),
    ("active_substance", "Suspect active substance", "Active substance", {}),
    ("route", "Suspect active substance", "Route", {}),
    ("dose", "Suspect active substance", "Dose", {}),
    ("frequency", "Suspect active substance", "Frequency", {}),
    ("indication", "Suspect active substance", "Indication", {}),
    ("duration", "Suspect active substance", "Duration", {}),
    ("reported_term", "Adverse event", "Reported term", {}),
    # Not written in the article: a proposal of the model, on the passage of the reported term.
    (
        "meddra_preferred_term",
        "Adverse event",
        "MedDRA preferred term",
        {"derived_from": "reported_term"},
    ),
    ("event_onset", "Adverse event", "Onset", {}),
    ("event_outcome", "Adverse event", "Outcome", {}),
    ("seriousness", "Seriousness", "Seriousness", {"values": ["serious", "non_serious"]}),
    ("seriousness_criterion", "Seriousness", "Criterion", {}),
    ("reporter", "Primary source", "Reporter", {}),
    ("reporter_country", "Primary source", "Country", {}),
]


def upgrade() -> None:
    table = sa.table("case_schema", sa.column("field_key", sa.Text), sa.column("definition", JSONB))
    op.bulk_insert(
        table,
        [
            {
                "field_key": key,
                "definition": {
                    "label": label,
                    "section": section,
                    "order": number,
                    "type": "text",
                    "active": True,
                    "todo": TODO,
                    **extra,
                },
            }
            for number, (key, section, label, extra) in enumerate(FIELDS, 1)
        ],
    )


def downgrade() -> None:
    # Stops with a foreign key error if a case already uses a field: nothing is half removed.
    keys = [key for key, *_ in FIELDS]
    op.get_bind().execute(
        sa.text("DELETE FROM case_schema WHERE field_key = ANY(:keys)"), {"keys": keys}
    )
