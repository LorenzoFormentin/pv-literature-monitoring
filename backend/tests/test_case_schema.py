"""Case schema, priority rules and the output of the extraction. Rows are rolled back."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from agent.azure import strict_schema
from agent.case_extraction import ExtractionOutput
from agent.case_schema import load_fields
from agent.priority_registry import (
    DEFAULT_VERSION,
    VERSION_KEY,
    active_rules,
    load_rules,
)
from app.models import CaseSchema

FIGMA_KEYS = [
    "patient_age",
    "patient_sex",
    "active_substance",
    "route",
    "dose",
    "frequency",
    "indication",
    "duration",
    "reported_term",
    "meddra_preferred_term",
    "event_onset",
    "event_outcome",
    "seriousness",
    "seriousness_criterion",
    "reporter",
    "reporter_country",
]


@pytest.fixture
def db(engines: tuple[Engine, Engine]) -> Iterator[Session]:
    with engines[1].connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


def change(db: Session, key: str, **definition: object) -> None:
    row = db.scalars(select(CaseSchema).where(CaseSchema.field_key == key)).one()
    row.definition = row.definition | definition
    db.flush()


def test_the_starting_fields_are_the_figma_ones_and_all_placeholders(db: Session) -> None:
    fields = load_fields(db)
    assert fields.keys == FIGMA_KEYS
    assert all("TODO(info-mancante)" in (f.definition.todo or "") for f in fields.fields)
    derived = {f.key: f.definition.derived_from for f in fields.fields if f.definition.derived_from}
    assert derived == {"meddra_preferred_term": "reported_term"}
    assert (
        "- seriousness (Seriousness, Seriousness): one of serious, non_serious" in fields.render()
    )
    assert "your proposal, from the field reported_term" in fields.render()


def test_the_version_follows_the_active_definitions(db: Session) -> None:
    first = load_fields(db).version
    assert load_fields(db).version == first and first.startswith("case_schema#")
    change(db, "dose", label="Dose and unit")
    renamed = load_fields(db).version
    assert renamed != first
    change(db, "dose", active=False)
    switched_off = load_fields(db)
    assert "dose" not in switched_off.keys and switched_off.version not in (first, renamed)


@pytest.mark.parametrize(
    ("key", "change_to"),
    [
        ("meddra_preferred_term", {"derived_from": "nothing"}),
        ("meddra_preferred_term", {"derived_from": "seriousness_criterion", "label": "x"}),
        ("seriousness", {"values": ["serious"]}),
        ("route", {"label": " "}),
        ("route", {"type": "number"}),
        ("route", {"unexpected": 1}),
    ],
)
def test_unusable_definitions_are_refused(db: Session, key: str, change_to: dict) -> None:
    if key == "meddra_preferred_term" and change_to.get("label"):
        change(db, "seriousness_criterion", derived_from="reported_term")
    change(db, key, **change_to)
    with pytest.raises((ValueError, ValidationError)):
        load_fields(db)


def test_a_schema_without_active_fields_is_refused(db: Session) -> None:
    for key in FIGMA_KEYS:
        change(db, key, active=False)
    with pytest.raises(ValueError, match="no active field"):
        load_fields(db)


class Settings:
    def __init__(self, value: object = None) -> None:
        self.value = value

    def get(self, model: type, key: str) -> object:
        assert key == VERSION_KEY
        return None if self.value is None else model(key=key, value=self.value)


def test_the_placeholder_priority_rules_follow_the_seriousness() -> None:
    rules = load_rules(DEFAULT_VERSION)
    assert rules.version.startswith("v1#") and "TODO(info-mancante)" in (rules.rules.todo or "")
    assert [rules.priority_for(s) for s in ("serious", "non_serious", None)] == [
        "high",
        "low",
        "medium",
    ]


def write(root: Path, text: str, number: int = 1) -> None:
    (root / f"v{number}.json").write_bytes(text.encode())


def test_rules_version_follows_the_content_not_the_line_endings(tmp_path: Path) -> None:
    body = '{"priority": {"serious": "high"},\n"default": "low"}'
    write(tmp_path, body)
    first = load_rules(1, tmp_path).version
    write(tmp_path, body.replace("\n", "\r\n"))
    assert load_rules(1, tmp_path).version == first
    write(tmp_path, body.replace("low", "medium"))
    assert load_rules(1, tmp_path).version != first


@pytest.mark.parametrize(
    "text",
    [
        '{"priority": {"serious": "urgent"}, "default": "low"}',
        '{"priority": {"unknown": "low"}, "default": "low"}',
        '{"priority": {}}',
        '{"priority": {}, "default": "low", "other": 1}',
    ],
)
def test_malformed_rules_are_refused(tmp_path: Path, text: str) -> None:
    write(tmp_path, text)
    with pytest.raises(ValidationError):
        load_rules(1, tmp_path)


def test_the_active_rules_come_from_the_settings(tmp_path: Path) -> None:
    write(tmp_path, '{"priority": {"serious": "high"}, "default": "low"}', 2)
    assert active_rules(Settings(2), tmp_path).priority_for("non_serious") == "low"
    assert active_rules(Settings(), Path("agent/priority_rules")).version.startswith("v1#")
    for wrong in ("2", 0, 1.5, True):
        with pytest.raises((ValueError, FileNotFoundError)):
            active_rules(Settings(wrong), tmp_path)
    with pytest.raises(FileNotFoundError):
        active_rules(Settings(3), tmp_path)


def test_the_output_fits_the_strict_schema_of_the_provider() -> None:
    def check(node: object) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert sorted(node["required"]) == sorted(node["properties"])
            for value in node.values():
                check(value)
        elif isinstance(node, list):
            for item in node:
                check(item)

    check(strict_schema(ExtractionOutput))


def test_a_value_cannot_be_blank() -> None:
    good = {"cases": [{"fields": [{"key": "dose", "value": "20 mg", "passages": [1]}]}]}
    ExtractionOutput.model_validate(good)
    for bad in (" ", 5):
        with pytest.raises(ValidationError):
            ExtractionOutput.model_validate(
                {"cases": [{"fields": [{"key": "dose", "value": bad, "passages": []}]}]}
            )
