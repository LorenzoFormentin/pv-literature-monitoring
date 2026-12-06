"""Versioned exclusion criteria of the screening: agent/criteria/v<number>.json (plan 6 and 7.1).

Like the prompts, a released version is never edited: a change is a new file. The active number is
in app_settings. The recorded version carries a hash of the file, so a silent edit stays visible.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator
from sqlalchemy.orm import Session

from app.models import AppSetting

CRITERIA = Path(__file__).parent / "criteria"
VERSION_KEY = "screening_criteria_version"
DEFAULT_VERSION = 1
_NONE = (
    "No exclusion criteria are configured: do not exclude an article for any reason other than "
    "that it describes no possible adverse event for a monitored product."
)

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Criterion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,62}$")]
    text: NonBlank


class CriteriaFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    todo: str | None = None  # marks what the team still has to define
    criteria: list[Criterion]

    @model_validator(mode="after")
    def unique_ids(self) -> "CriteriaFile":
        ids = [criterion.id for criterion in self.criteria]
        if len(ids) != len(set(ids)):
            raise ValueError("criteria ids must be unique")
        return self


@dataclass(frozen=True)
class Criteria:
    version: str  # v<number>#<hash of the file>
    criteria: list[Criterion]

    @property
    def ids(self) -> set[str]:
        return {criterion.id for criterion in self.criteria}

    def render(self) -> str:
        """The text for the prompt."""
        if not self.criteria:
            return _NONE
        return "\n".join(f"- {criterion.id}: {criterion.text}" for criterion in self.criteria)


def load_criteria(number: int, root: Path = CRITERIA) -> Criteria:
    if not isinstance(number, int) or number < 1 or not re.fullmatch(r"\d+", str(number)):
        raise ValueError(f"Invalid criteria version: {number!r}")
    # read_text turns CRLF into LF, so the hash is the same on every machine.
    text = (root / f"v{number}.json").read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode()).hexdigest()[:8]
    return Criteria(f"v{number}#{digest}", CriteriaFile.model_validate_json(text).criteria)


def active_criteria(db: Session, root: Path = CRITERIA) -> Criteria:
    setting = db.get(AppSetting, VERSION_KEY)
    number = setting.value if setting else DEFAULT_VERSION
    if type(number) is not int:
        raise ValueError(f"app_settings.{VERSION_KEY} must be a positive integer, got {number!r}")
    return load_criteria(number, root)
