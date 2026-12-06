"""Versioned priority rules: agent/priority_rules/v<number>.json (plan 7.1, ticket T16).

Priority only orders the work lists. The rules depend mainly on seriousness. Like the prompts and
the screening criteria, a released file is never edited; the active number is in app_settings and
the recorded version carries a hash of the file.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.models import AppSetting

RULES = Path(__file__).parent / "priority_rules"
VERSION_KEY = "priority_rules_version"
DEFAULT_VERSION = 1

Priority = Literal["high", "medium", "low"]
Seriousness = Literal["serious", "non_serious"]


class RulesFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    todo: str | None = None  # marks what the team still has to define
    priority: dict[Seriousness, Priority]  # by seriousness
    default: Priority  # seriousness not stated by the article


@dataclass(frozen=True)
class PriorityRules:
    version: str  # v<number>#<hash of the file>
    rules: RulesFile

    def priority_for(self, seriousness: str | None) -> str:
        return self.rules.priority.get(seriousness, self.rules.default)  # type: ignore[call-overload]


def load_rules(number: int, root: Path = RULES) -> PriorityRules:
    if type(number) is not int or number < 1 or not re.fullmatch(r"\d+", str(number)):
        raise ValueError(f"Invalid priority rules version: {number!r}")
    # read_text turns CRLF into LF, so the hash is the same on every machine.
    text = (root / f"v{number}.json").read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode()).hexdigest()[:8]
    return PriorityRules(f"v{number}#{digest}", RulesFile.model_validate_json(text))


def active_rules(db: Session, root: Path = RULES) -> PriorityRules:
    setting = db.get(AppSetting, VERSION_KEY)
    number = setting.value if setting else DEFAULT_VERSION
    if type(number) is not int:
        raise ValueError(f"app_settings.{VERSION_KEY} must be a positive integer, got {number!r}")
    return load_rules(number, root)
