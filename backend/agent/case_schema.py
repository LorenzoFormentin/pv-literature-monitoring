"""The fields of the case form, read from the table case_schema (plan 7.1, ticket T16).

The table is the source; a migration seeded the starting fields, all placeholders. The version is a
hash of the active definitions, so any change shows in the records without a number to remember.
A field that is no longer wanted gets `active: false`: cases already refer to it.
"""

import hashlib
import json
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CaseSchema

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
# These two fields are also columns of `cases` (ADR 0015).
SERIOUSNESS_KEY = "seriousness"
CRITERION_KEY = "seriousness_criterion"
SERIOUSNESS_LEVELS = ("fatal_life_threatening", "other_serious", "not_serious")


class FieldDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: NonBlank
    section: NonBlank
    order: int
    type: Literal["text"]
    active: bool
    todo: str | None = None  # marks what the team still has to define
    # A proposal of the model, not written in the article: it relies on the passages of this field.
    derived_from: str | None = None
    values: list[NonBlank] | None = None  # the only values allowed, if the field is closed


@dataclass(frozen=True)
class SchemaField:
    id: int
    key: str
    definition: FieldDefinition


@dataclass(frozen=True)
class CaseFields:
    version: str  # case_schema#<hash of the active definitions>
    fields: list[SchemaField]

    @property
    def keys(self) -> list[str]:
        return [field.key for field in self.fields]

    def render(self) -> str:
        """The text for the prompt: the keys the answer must use, in the order of the form."""
        lines = []
        for field in self.fields:
            d = field.definition
            line = f"- {field.key} ({d.section}, {d.label})"
            if d.values:
                line += ": one of " + ", ".join(d.values)
            if d.derived_from:
                line += f": your proposal, from the field {d.derived_from}; it needs no passage"
            lines.append(line)
        return "\n".join(lines)


def load_fields(db: Session) -> CaseFields:
    """The active fields. Raises ValueError if the definitions cannot be used."""
    rows = db.scalars(select(CaseSchema)).all()
    fields = [
        SchemaField(row.id, row.field_key, FieldDefinition.model_validate(row.definition))
        for row in rows
    ]
    fields = sorted((f for f in fields if f.definition.active), key=lambda f: f.definition.order)
    if not fields:
        raise ValueError("The case schema has no active field")
    by_key = {field.key: field for field in fields}
    for field in fields:
        source = field.definition.derived_from
        if source and (source not in by_key or by_key[source].definition.derived_from):
            raise ValueError(f"Field {field.key} must derive from an active field that does not")
        if field.key == SERIOUSNESS_KEY and set(field.definition.values or []) != set(
            SERIOUSNESS_LEVELS
        ):
            raise ValueError(
                "The seriousness field must allow exactly " + ", ".join(SERIOUSNESS_LEVELS)
            )
    canonical = json.dumps(
        [(f.key, f.definition.model_dump()) for f in sorted(fields, key=lambda f: f.key)],
        sort_keys=True,
    )
    digest = hashlib.sha256(canonical.encode()).hexdigest()[:8]
    return CaseFields(f"case_schema#{digest}", fields)
