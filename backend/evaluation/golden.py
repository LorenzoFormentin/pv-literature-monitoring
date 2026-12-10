"""Golden set format v1 (plan 11, ADR 0030): model, validator, hash check and operator sheets.

A real golden set holds references and hashes only, never article text, and lives only under
`STORAGE_PATH/golden/` (outside git). Only a set marked `synthetic` may carry invented text.
"""

import csv
import hashlib
import io
import json
import unicodedata
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

FORMAT = "golden-set/v1"
SHEET_FORMAT = "golden-sheet/v1"
Key = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class GoldenCase(BaseModel):
    """One case as the operators annotated it: field key -> value (None = not reported)."""

    model_config = ConfigDict(extra="forbid")

    key: Key
    fields: dict[str, Text | None]


class GoldenArticle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: Key
    # Real sets: the reference into the local database and storage, and what it was annotated on.
    article_id: int | None = None
    source_url: str | None = None
    original_sha256: Sha256 | None = None
    text_sha256: Sha256 | None = None
    # Synthetic sets only: the invented article.
    title: Text | None = None
    text: list[Text] | None = None
    # The annotation.
    relevant: bool
    safety_information: bool = False
    cases: list[GoldenCase] = Field(default_factory=list)
    annotator: Text | None = None
    annotated_on: date | None = None
    notes: str | None = None


class DuplicatePair(BaseModel):
    """Two articles (article keys) or two cases (case keys) the operators know are the same."""

    model_config = ConfigDict(extra="forbid")

    level: Literal["article", "case"]
    first: Key
    second: Key


class GoldenSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["golden-set/v1"]
    synthetic: bool
    case_schema_version: str | None = None
    articles: list[GoldenArticle]
    duplicates: list[DuplicatePair] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_set(self) -> Self:
        errors = []
        article_keys = [a.key for a in self.articles]
        case_keys = [c.key for a in self.articles for c in a.cases]
        for name, keys in (("article", article_keys), ("case", case_keys)):
            if repeated := sorted({k for k in keys if keys.count(k) > 1}):
                errors.append(f"repeated {name} keys {repeated}")
        field_sets = {tuple(sorted(c.fields)) for a in self.articles for c in a.cases}
        if len(field_sets) > 1:
            errors.append("the cases do not all have the same field keys")
        for article in self.articles:
            where = f"article {article.key}"
            invented = (article.title, article.text)
            references = (article.article_id, article.original_sha256, article.text_sha256)
            if self.synthetic:
                if None in invented:
                    errors.append(f"{where}: a synthetic article needs title and text")
                if any(value is not None for value in references):
                    errors.append(f"{where}: a synthetic article has no database reference")
            else:
                # Never real article text in a golden set: references and hashes only.
                if any(value is not None for value in invented):
                    errors.append(f"{where}: a real golden set must not hold title or text")
                if None in references:
                    errors.append(f"{where}: article_id, original_sha256, text_sha256 required")
            if article.cases and not article.relevant:
                errors.append(f"{where}: cases are annotated only on relevant articles")
        known = {"article": set(article_keys), "case": set(case_keys)}
        pairs = set()
        for pair in self.duplicates:
            if pair.first == pair.second:
                errors.append(f"duplicate pair {pair.first}: an item is not its own duplicate")
            if not {pair.first, pair.second} <= known[pair.level]:
                errors.append(f"duplicate pair {pair.first}-{pair.second}: unknown {pair.level}")
            pair_key = (pair.level, frozenset((pair.first, pair.second)))
            if pair_key in pairs:
                errors.append(f"duplicate pair {pair.first}-{pair.second}: repeated")
            pairs.add(pair_key)
        if errors:
            raise ValueError("; ".join(errors))
        return self


def load(path: Path) -> GoldenSet:
    return GoldenSet.model_validate_json(path.read_bytes())


def normalize(value: str | None) -> str | None:
    """How a field value is compared: Unicode NFC, case and inner spaces ignored."""
    if value is None:
        return None
    text = " ".join(unicodedata.normalize("NFC", value).casefold().split())
    return text or None


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def golden_folder(storage_path: Path) -> Path:
    return storage_path / "golden"


def inside_golden_folder(storage_path: Path, folder: Path) -> Path:
    """Where real golden data may be written: only under STORAGE_PATH/golden (outside git)."""
    root = golden_folder(storage_path).resolve()
    resolved = folder.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"Golden data is written only under {golden_folder(storage_path)}")
    return resolved


def stale_articles(golden: GoldenSet, storage_path: Path, recorded: dict[int, str | None]) -> list:
    """Articles whose original or extracted text no longer matches what was annotated.

    `recorded` is article_id -> SHA-256 of the original stored in the database. A changed item
    is no longer valid for measuring: it is reported, never fixed here.
    """
    problems = []
    for article in golden.articles:
        if golden.synthetic:
            continue
        where = f"article {article.key} (id {article.article_id})"
        if article.article_id not in recorded:
            problems.append(f"{where}: not in the database")
            continue
        if recorded[article.article_id] != article.original_sha256:
            problems.append(f"{where}: the original changed")
        text = storage_path / "extracted" / f"{article.article_id}.json"
        if not text.is_file():
            problems.append(f"{where}: the extracted text is missing")
        elif sha256_file(text) != article.text_sha256:
            problems.append(f"{where}: the extracted text changed")
    return problems


# --- Operator sheets: CSV that Excel and LibreOffice in Italian open as columns. ---

ARTICLE_COLUMNS = (
    "key",
    "article_id",
    "source",
    "title",
    "url",
    "relevant",
    "safety_information",
    "cases",
    "annotator",
    "annotated_on",
    "notes",
)
DUPLICATE_COLUMNS = ("level", "first", "second", "notes")
SEPARATOR = ";"  # the list separator of Excel with Italian regional settings
YES = {"yes", "y", "si", "sì", "true", "1"}
NO = {"no", "n", "false", "0"}


class SheetArticle(BaseModel):
    """What the sheet generator knows about one candidate article (from the local database)."""

    key: Key
    article_id: int
    source: str
    title: str
    url: str | None
    original_sha256: Sha256
    text_sha256: Sha256


class Manifest(BaseModel):
    """Written next to the sheets: the references and hashes the operators must not edit."""

    model_config = ConfigDict(extra="forbid")

    format: Literal["golden-sheet/v1"]
    created_on: date
    case_schema_version: str
    field_keys: list[str]
    selection: dict[str, int | str | list[int]]
    articles: list[SheetArticle]


def _cell(value: object) -> str:
    """Text from a website must not become a spreadsheet formula (CSV injection)."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _write(path: Path, header: tuple[str, ...] | list[str], rows: list[list[object]]) -> None:
    # UTF-8 with BOM: Excel then reads accents correctly; LibreOffice asks and proposes UTF-8.
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, delimiter=SEPARATOR, lineterminator="\r\n")
        writer.writerow(header)
        writer.writerows([[_cell(value) for value in row] for row in rows])


def write_sheets(folder: Path, manifest: Manifest) -> None:
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    _write(
        folder / "articles.csv",
        ARTICLE_COLUMNS,
        [
            [a.key, a.article_id, a.source, a.title, a.url, "", "", "", "", "", ""]
            for a in manifest.articles
        ],
    )
    _write(folder / "cases.csv", ["article_key", "case_key", *manifest.field_keys, "notes"], [])
    _write(folder / "duplicates.csv", DUPLICATE_COLUMNS, [])


def _read(path: Path, required: tuple[str, ...] | list[str]) -> list[dict[str, str]]:
    """Rows of a sheet saved by Excel or LibreOffice: separator ';' or ',', UTF-8 with or without
    BOM. Other encodings are refused with what to do, not guessed."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"{path.name}: not UTF-8; save it again as 'CSV UTF-8'") from None
    header = text.splitlines()[0] if text.strip() else ""
    separator = ";" if header.count(";") >= header.count(",") else ","
    # StringIO, not splitlines: a note may hold a line break inside quotes.
    rows = list(csv.DictReader(io.StringIO(text, newline=""), delimiter=separator))
    columns = [name.strip() for name in next(csv.reader([header], delimiter=separator), [])]
    if missing := [name for name in required if name not in columns]:
        raise ValueError(f"{path.name}: missing columns {missing}")
    clean = []
    for row in rows:
        values = {(k or "").strip(): (v or "").strip() for k, v in row.items() if k is not None}
        if any(values.values()):
            clean.append(values)
    return clean


def _yes_no(value: str, where: str, *, empty: bool | None) -> bool:
    folded = value.casefold()
    if folded in YES:
        return True
    if folded in NO:
        return False
    if not folded and empty is not None:
        return empty
    raise ValueError(f"{where}: write yes or no, not {value!r}")


def _date(value: str, where: str) -> date | None:
    if not value:
        return None
    # ISO, or the day/month/year Excel in Italian shows after it reformats an ISO date.
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    raise ValueError(f"{where}: date {value!r} is not YYYY-MM-DD")


def read_sheets(folder: Path) -> GoldenSet:
    """The annotated sheets as a golden set v1. Raises ValueError listing what to fix."""
    manifest = Manifest.model_validate_json((folder / "manifest.json").read_bytes())
    references = {a.key: a for a in manifest.articles}
    errors: list[str] = []
    cases: dict[str, list[GoldenCase]] = {}
    for number, row in enumerate(
        _read(folder / "cases.csv", ["article_key", "case_key", *manifest.field_keys]), 2
    ):
        where = f"cases.csv row {number}"
        if row["article_key"] not in references:
            errors.append(f"{where}: unknown article {row['article_key']!r}")
            continue
        try:
            case = GoldenCase(
                key=row["case_key"],
                fields={k: row[k] or None for k in manifest.field_keys},
            )
        except ValueError as error:
            errors.append(f"{where}: {_first_error(error)}")
            continue
        cases.setdefault(row["article_key"], []).append(case)
    articles = []
    seen = set()
    for number, row in enumerate(_read(folder / "articles.csv", ARTICLE_COLUMNS), 2):
        where = f"articles.csv row {number}"
        reference = references.get(row["key"])
        if reference is None or str(reference.article_id) != row["article_id"]:
            errors.append(f"{where}: key and article_id must stay as generated")
            continue
        seen.add(row["key"])
        try:
            relevant = _yes_no(row["relevant"], f"{where} relevant", empty=None)
            safety = _yes_no(row["safety_information"], f"{where} safety_information", empty=False)
            annotated = cases.get(row["key"], [])
            if row["cases"] and row["cases"] != str(len(annotated)):
                errors.append(
                    f"{where}: cases says {row['cases']}, cases.csv has {len(annotated)} rows"
                )
            articles.append(
                GoldenArticle(
                    key=reference.key,
                    article_id=reference.article_id,
                    source_url=reference.url,
                    original_sha256=reference.original_sha256,
                    text_sha256=reference.text_sha256,
                    relevant=relevant,
                    safety_information=safety,
                    cases=annotated,
                    annotator=row["annotator"] or None,
                    annotated_on=_date(row["annotated_on"], f"{where} annotated_on"),
                    notes=row["notes"] or None,
                )
            )
        except ValueError as error:
            errors.append(_first_error(error))
    if missing := sorted(references.keys() - seen):
        errors.append(f"articles.csv: rows missing for {missing}")
    duplicates = []
    for number, row in enumerate(_read(folder / "duplicates.csv", DUPLICATE_COLUMNS), 2):
        try:
            duplicates.append(
                DuplicatePair(level=row["level"], first=row["first"], second=row["second"])
            )
        except ValueError as error:
            errors.append(f"duplicates.csv row {number}: {_first_error(error)}")
    if errors:
        raise ValueError("\n".join(errors))
    try:
        return GoldenSet(
            format=FORMAT,
            synthetic=False,
            case_schema_version=manifest.case_schema_version,
            articles=articles,
            duplicates=duplicates,
        )
    except ValueError as error:
        raise ValueError(_first_error(error)) from None


def _first_error(error: ValueError) -> str:
    """The reasons, never the input: a cell can hold patient data."""
    if isinstance(error, ValidationError):
        return "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'set'}: {e['msg']}" for e in error.errors()
        )
    return str(error)


def write_golden(folder: Path, golden: GoldenSet) -> Path:
    target = folder / "golden.json"
    target.write_text(
        json.dumps(golden.model_dump(mode="json", exclude_none=True), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return target
