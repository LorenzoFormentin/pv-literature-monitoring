"""Case schema, priority rules and the output of the extraction. Rows are rolled back."""

from collections.abc import Iterator
from datetime import date, timedelta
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
    assert derived == {  # proposals of the model: no passage of their own (ADR 0015, ADR 0027)
        "meddra_preferred_term": "reported_term",
        "seriousness": "reported_term",
        "seriousness_criterion": "reported_term",
    }
    assert "one of fatal_life_threatening, other_serious, not_serious" in fields.render()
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


GOOD_RULES = """{
  "weights": {"age": 0.6, "seriousness": 0.4},
  "max_age_days": 15,
  "seriousness": {
    "fatal_life_threatening": 1.0, "other_serious": 0.5, "not_serious": 0.0, "not_stated": 0.5
  },
  "thresholds": {"high": 0.66, "medium": 0.33}
}"""


def test_the_priority_follows_the_age_and_the_seriousness() -> None:
    rules = load_rules(DEFAULT_VERSION)
    assert rules.version.startswith("v2#") and "TODO(info-mancante)" in (rules.rules.todo or "")
    today = date(2026, 12, 9)

    def priority(seriousness: str | None, days: int, status: str = "to_be_reviewed"):
        return rules.priority_for(status, today - timedelta(days=days), seriousness, today)

    # score = 0.6 * days / 15 + 0.4 * weight (1, 0.5, 0); high from 0.66, medium from 0.33
    assert priority("fatal_life_threatening", 0) == "medium"  # 0.4
    assert priority("fatal_life_threatening", 6) == "medium"  # 0.64
    assert priority("fatal_life_threatening", 7) == "high"  # 0.68
    assert priority("other_serious", 0) == "low"  # 0.2
    assert priority("other_serious", 4) == "medium"  # 0.36
    assert priority("not_serious", 8) == "low"  # 0.32
    assert priority("not_serious", 9) == "medium"  # 0.36
    assert priority("not_serious", 15) == "medium"  # 0.6
    assert priority(None, 15) == "high"  # not stated counts as other_serious: 0.8
    assert priority("not_serious", 400) == priority("not_serious", 15)  # the age stops at 15
    assert priority("fatal_life_threatening", -3) == priority("fatal_life_threatening", 0)
    assert priority("fatal_life_threatening", 20, "approved") is None  # closed: no priority
    assert priority("fatal_life_threatening", 20, "in_progress") == "high"


def write(root: Path, text: str, number: int = 1) -> None:
    (root / f"v{number}.json").write_bytes(text.encode())


def test_rules_version_follows_the_content_not_the_line_endings(tmp_path: Path) -> None:
    write(tmp_path, GOOD_RULES)
    first = load_rules(1, tmp_path).version
    write(tmp_path, GOOD_RULES.replace("\n", "\r\n"))
    assert load_rules(1, tmp_path).version == first
    write(tmp_path, GOOD_RULES.replace("0.33", "0.30"))
    assert load_rules(1, tmp_path).version != first


@pytest.mark.parametrize(
    "change",
    [
        ("0.66", "0.2"),  # high below medium
        ('"max_age_days": 15', '"max_age_days": 0'),
        ('"not_serious": 0.0,', '"unknown": 0.0,'),
        ('"thresholds": {"high": 0.66, "medium": 0.33}', '"thresholds": {"high": 0.66}'),
        ('"max_age_days": 15,', '"max_age_days": 15, "other": 1,'),
    ],
)
def test_malformed_rules_are_refused(tmp_path: Path, change: tuple[str, str]) -> None:
    write(tmp_path, GOOD_RULES.replace(*change))
    with pytest.raises(ValueError):
        load_rules(1, tmp_path)


def test_the_active_rules_come_from_the_settings(tmp_path: Path) -> None:
    write(tmp_path, GOOD_RULES, 3)
    assert active_rules(Settings(3), tmp_path).version.startswith("v3#")
    assert active_rules(Settings(), Path("agent/priority_rules")).version.startswith("v2#")
    for wrong in ("2", 0, 1.5, True):
        with pytest.raises((ValueError, FileNotFoundError)):
            active_rules(Settings(wrong), tmp_path)
    with pytest.raises(FileNotFoundError):
        active_rules(Settings(4), tmp_path)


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
