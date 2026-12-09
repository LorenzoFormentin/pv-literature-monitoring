"""Versioned priority rules: agent/priority_rules/v<number>.json (plan 7.1, ADR 0027).

The priority only orders the work lists and is never stored: it is computed every time a case is
read, from the days since day zero (capped) and the seriousness, so a case rises as it ages:

    score = weights.age * min(days since day zero, max_age_days) / max_age_days
          + weights.seriousness * (weight of the seriousness)

Only open cases (to be reviewed, in progress) have a priority. Like the prompts and the screening
criteria, a released file is never edited; the active number is in app_settings and the recorded
version carries a hash of the file.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import ColumnElement, Date, Numeric, case, cast, func, literal
from sqlalchemy.orm import Session

from agent.case_schema import SERIOUSNESS_LEVELS
from app.models import AppSetting, Case

RULES = Path(__file__).parent / "priority_rules"
VERSION_KEY = "priority_rules_version"
DEFAULT_VERSION = 2

Priority = Literal["high", "medium", "low"]
OPEN_STATUSES = ("to_be_reviewed", "in_progress")


class Weights(BaseModel):
    model_config = ConfigDict(extra="forbid")
    age: Decimal
    seriousness: Decimal


class Thresholds(BaseModel):
    model_config = ConfigDict(extra="forbid")
    high: Decimal
    medium: Decimal


class RulesFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    todo: str | None = None  # marks what the team still has to define
    weights: Weights
    max_age_days: int
    seriousness: dict[
        Literal["fatal_life_threatening", "other_serious", "not_serious", "not_stated"], Decimal
    ]
    thresholds: Thresholds


@dataclass(frozen=True)
class PriorityRules:
    version: str  # v<number>#<hash of the file>
    rules: RulesFile

    def score(self, day_zero: date, seriousness: str | None, today: date | None = None) -> Decimal:
        today = today or datetime.now(UTC).date()
        age = min(max((today - day_zero).days, 0), self.rules.max_age_days)
        weight = self.rules.seriousness.get(seriousness or "not_stated", None)
        if weight is None:
            weight = self.rules.seriousness["not_stated"]
        return self.rules.weights.age * age / self.rules.max_age_days + (
            self.rules.weights.seriousness * weight
        )

    def label(self, score: Decimal) -> str:
        if score >= self.rules.thresholds.high:
            return "high"
        return "medium" if score >= self.rules.thresholds.medium else "low"

    def priority_for(
        self, status: str, day_zero: date, seriousness: str | None, today: date | None = None
    ) -> str | None:
        """None for a case that is no longer open."""
        if status not in OPEN_STATUSES:
            return None
        return self.label(self.score(day_zero, seriousness, today))

    def sql(self) -> ColumnElement[str]:
        """The same rule as a SQL expression on `cases`, for filters and sorting."""
        r = self.rules
        today = cast(func.timezone("UTC", func.now()), Date)
        age = func.least(func.greatest(today - Case.day_zero, 0), r.max_age_days)
        not_stated = r.seriousness["not_stated"]
        weight = case(
            *(
                (Case.seriousness == name, literal(r.seriousness[name]))
                for name in SERIOUSNESS_LEVELS
            ),
            else_=literal(not_stated),
        )
        score = cast(literal(r.weights.age), Numeric) * cast(age, Numeric) / r.max_age_days + (
            cast(literal(r.weights.seriousness), Numeric) * cast(weight, Numeric)
        )
        return case(
            (Case.status.not_in(OPEN_STATUSES), None),
            (score >= r.thresholds.high, "high"),
            (score >= r.thresholds.medium, "medium"),
            else_="low",
        )


def load_rules(number: int, root: Path = RULES) -> PriorityRules:
    if type(number) is not int or number < 1 or not re.fullmatch(r"\d+", str(number)):
        raise ValueError(f"Invalid priority rules version: {number!r}")
    # read_text turns CRLF into LF, so the hash is the same on every machine.
    text = (root / f"v{number}.json").read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode()).hexdigest()[:8]
    rules = RulesFile.model_validate_json(text)
    if rules.max_age_days < 1 or rules.thresholds.high < rules.thresholds.medium:
        raise ValueError("Invalid priority rules: max_age_days and thresholds")
    return PriorityRules(f"v{number}#{digest}", rules)


def active_rules(db: Session, root: Path = RULES) -> PriorityRules:
    setting = db.get(AppSetting, VERSION_KEY)
    number = setting.value if setting else DEFAULT_VERSION
    if type(number) is not int:
        raise ValueError(f"app_settings.{VERSION_KEY} must be a positive integer, got {number!r}")
    return load_rules(number, root)
