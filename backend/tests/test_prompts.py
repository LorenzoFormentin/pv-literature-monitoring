from pathlib import Path

import pytest

from agent.prompt_registry import PROMPTS, load_prompt


def write(root: Path, text: bytes) -> None:
    (root / "sample").mkdir(exist_ok=True)
    (root / "sample" / "v1.md").write_bytes(text)


def test_render_and_version(tmp_path: Path) -> None:
    write(tmp_path, b"Look for $thing. It costs $$1.\n")
    rendered = load_prompt("sample", 1, tmp_path).render(thing="cubes")
    assert rendered.instructions == "Look for cubes. It costs $1.\n"
    assert rendered.version.startswith("sample@v1#")


def test_the_version_follows_the_content_not_the_line_endings(tmp_path: Path) -> None:
    write(tmp_path, b"One\nTwo\n")
    first = load_prompt("sample", 1, tmp_path).version
    write(tmp_path, b"One\r\nTwo\r\n")
    assert load_prompt("sample", 1, tmp_path).version == first
    write(tmp_path, b"One\nThree\n")
    assert load_prompt("sample", 1, tmp_path).version != first


@pytest.mark.parametrize("variables", [{}, {"thing": "a", "other": "b"}])
def test_variables_must_match(tmp_path: Path, variables: dict[str, str]) -> None:
    write(tmp_path, b"Look for $thing.")
    with pytest.raises(ValueError, match="takes"):
        load_prompt("sample", 1, tmp_path).render(**variables)


def test_unknown_version_or_name(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_prompt("sample", 2, tmp_path)
    with pytest.raises(ValueError, match="Invalid prompt name"):
        load_prompt("../app", 1, tmp_path)


def test_every_prompt_of_the_repository_loads() -> None:
    files = list(PROMPTS.glob("*/*.md"))
    assert files
    for file in files:
        load_prompt(file.parent.name, int(file.stem.removeprefix("v")))
