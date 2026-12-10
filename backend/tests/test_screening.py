"""Criteria, prompt and output of the screening, without database or model."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from agent.criteria_registry import (
    DEFAULT_VERSION,
    VERSION_KEY,
    Criteria,
    Criterion,
    active_criteria,
    load_criteria,
)
from agent.prefilter import ProductTerms
from agent.screening import ScreeningOutput, prompt_for, render_products

PRODUCTS = [
    ProductTerms(1, ("examplamine", "Fictozen", "exam-amine")),
    ProductTerms(2, ("zorbatol",)),
]


def write(root: Path, text: str, number: int = 1) -> None:
    (root / f"v{number}.json").write_bytes(text.encode())


class Settings:
    def __init__(self, value: object = None) -> None:
        self.value = value

    def get(self, model: type, key: str) -> object:
        assert key == VERSION_KEY
        return None if self.value is None else model(key=key, value=self.value)


def test_the_placeholder_set_has_no_criteria_and_says_so() -> None:
    criteria = load_criteria(DEFAULT_VERSION)
    assert criteria.criteria == [] and criteria.version.startswith("v1#")
    assert "No exclusion criteria are configured" in criteria.render()
    assert "TODO(info-mancante)" in (Path("agent/criteria/v1.json")).read_text(encoding="utf-8")


def test_the_version_follows_the_content_not_the_line_endings(tmp_path: Path) -> None:
    write(tmp_path, '{\n"criteria": []\n}\n')
    first = load_criteria(1, tmp_path).version
    write(tmp_path, '{\r\n"criteria": []\r\n}\r\n')
    assert load_criteria(1, tmp_path).version == first
    write(tmp_path, '{"criteria": [{"id": "a", "text": "A"}]}')
    assert load_criteria(1, tmp_path).version != first


@pytest.mark.parametrize(
    "text",
    [
        '{"criteria": [{"id": "A b", "text": "x"}]}',
        '{"criteria": [{"id": "a", "text": " "}]}',
        '{"criteria": [{"id": "a", "text": "x"}, {"id": "a", "text": "y"}]}',
        '{"criteria": [], "other": 1}',
        "[]",
    ],
)
def test_a_malformed_set_is_refused(tmp_path: Path, text: str) -> None:
    write(tmp_path, text)
    with pytest.raises(ValidationError):
        load_criteria(1, tmp_path)


def test_the_active_version_comes_from_the_settings(tmp_path: Path) -> None:
    write(tmp_path, '{"criteria": [{"id": "a", "text": "A"}]}', 3)
    assert active_criteria(Settings(3), tmp_path).ids == {"a"}
    assert active_criteria(Settings(), Path("agent/criteria")).version.startswith("v1#")
    for wrong in ("3", 0, 1.5, True):
        with pytest.raises((ValueError, FileNotFoundError)):
            active_criteria(Settings(wrong), tmp_path)
    with pytest.raises(FileNotFoundError):
        active_criteria(Settings(4), tmp_path)


def test_the_prompt_names_the_products_and_the_criteria() -> None:
    criteria = Criteria("v2#x", [Criterion(id="no-reviews", text="Narrative reviews.")])
    rendered = prompt_for(criteria, PRODUCTS)
    assert "- examplamine (other names: Fictozen, exam-amine)\n- zorbatol" in rendered.instructions
    assert "- no-reviews: Narrative reviews." in rendered.instructions
    assert render_products(PRODUCTS).count("\n") == 1
    assert rendered.version.startswith("screening@v2#")
    assert "safety_information" in rendered.instructions and "pregnancy" in rendered.instructions


def test_an_exclusion_needs_a_criterion_and_only_an_exclusion() -> None:
    base = {"reason": "Because.", "passages": []}
    ScreeningOutput.model_validate(base | {"decision": "excluded", "excluded_by": ["a"]})
    ScreeningOutput.model_validate(base | {"decision": "relevant", "excluded_by": []})
    ScreeningOutput.model_validate(base | {"decision": "safety_information", "excluded_by": []})
    for bad in (
        {"decision": "excluded", "excluded_by": []},
        {"decision": "relevant", "excluded_by": ["a"]},
        {"decision": "safety_information", "excluded_by": ["a"]},
        {"decision": "maybe", "excluded_by": []},
        {"decision": "relevant", "excluded_by": [], "reason": " "},
        {"decision": "relevant", "excluded_by": [], "extra": 1},
    ):
        with pytest.raises(ValidationError):
            ScreeningOutput.model_validate(base | bad)
