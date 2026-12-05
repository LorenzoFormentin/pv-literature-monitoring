"""Versioned prompt files: agent/prompts/<name>/v<number>.md (plan 6.1, ADR 0012).

A prompt holds instructions only; the text to analyse is passed apart. Callers ask for an exact
version, and the recorded version carries a hash of the file, so a silent edit stays visible.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from string import Template

PROMPTS = Path(__file__).parent / "prompts"
_NAME = re.compile(r"[a-z][a-z0-9_]*")


@dataclass(frozen=True)
class RenderedPrompt:
    instructions: str
    version: str  # <name>@v<number>#<hash of the file>


@dataclass(frozen=True)
class Prompt:
    version: str
    template: str

    def render(self, **variables: str) -> RenderedPrompt:
        """Fill the $name placeholders: exactly those, no more and no less. "$$" is a dollar."""
        template = Template(self.template)
        expected = set(template.get_identifiers())
        if expected != set(variables):
            raise ValueError(f"{self.version} takes {sorted(expected)}, got {sorted(variables)}")
        return RenderedPrompt(template.substitute(variables), self.version)


def load_prompt(name: str, number: int, root: Path = PROMPTS) -> Prompt:
    if not _NAME.fullmatch(name):
        raise ValueError(f"Invalid prompt name: {name!r}")
    # read_text turns CRLF into LF, so the hash is the same on every machine.
    text = (root / name / f"v{number}.md").read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode()).hexdigest()[:8]
    return Prompt(f"{name}@v{number}#{digest}", text)
