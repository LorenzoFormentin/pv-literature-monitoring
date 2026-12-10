"""Golden set format, validator, operator sheets, metrics and the manual tools (T28, ADR 0030).

No database and no network. Every article, value and hash here is invented.
"""

import json
from pathlib import Path

import pytest

from agent.prompt_registry import RenderedPrompt
from evaluation import calibrate, metrics, prompt_regression
from evaluation import golden as g
from tests.golden_support import SYNTHETIC, TOKENS, GoldenLLM, synthetic_set

HASH = "a" * 64
OTHER = "b" * 64


def real_article(key: str = "A001", **change: object) -> dict:
    return {
        "key": key,
        "article_id": 7,
        "source_url": "https://journal.invalid/7",
        "original_sha256": HASH,
        "text_sha256": OTHER,
        "relevant": True,
        "cases": [{"key": f"{key}-C1", "fields": {"patient_age": "50 years"}}],
    } | change


def real_set(*articles: dict, **change: object) -> dict:
    return {"format": g.FORMAT, "synthetic": False, "articles": list(articles)} | change


def test_every_set_in_the_repository_is_synthetic() -> None:
    """Real annotations hold patient data and stay local: only synthetic sets are committed."""
    files = list(SYNTHETIC.parent.rglob("*.json"))
    sets = [f for f in files if json.loads(f.read_text(encoding="utf-8")).get("format")]
    assert sets
    for path in sets:
        assert g.load(path).synthetic, path


def test_a_real_set_holds_references_and_hashes_never_text() -> None:
    g.GoldenSet.model_validate(real_set(real_article()))
    with pytest.raises(ValueError, match="must not hold title or text"):
        g.GoldenSet.model_validate(real_set(real_article(text=["Copied article text."])))
    with pytest.raises(ValueError, match="text_sha256 required"):
        g.GoldenSet.model_validate(real_set(real_article(text_sha256=None)))
    with pytest.raises(ValueError, match="needs title and text"):
        g.GoldenSet.model_validate(real_set(real_article(), synthetic=True))


@pytest.mark.parametrize(
    ("articles", "duplicates", "message"),
    [
        ([real_article(), real_article()], [], "repeated article keys"),
        ([real_article(relevant=False)], [], "only on relevant articles"),
        ([real_article()], [{"level": "case", "first": "A001-C1", "second": "X"}], "unknown case"),
        ([real_article()], [{"level": "article", "first": "A001", "second": "A001"}], "its own"),
        (
            [real_article(), real_article("A002", cases=[{"key": "c", "fields": {"dose": "1"}}])],
            [],
            "same field keys",
        ),
    ],
)
def test_a_set_that_cannot_be_used_is_refused(
    articles: list, duplicates: list, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        g.GoldenSet.model_validate(real_set(*articles, duplicates=duplicates))


def test_an_item_whose_text_changed_is_reported_not_fixed(tmp_path: Path) -> None:
    extracted = tmp_path / "extracted"
    extracted.mkdir()
    (extracted / "7.json").write_bytes(b"invented extracted text")
    golden = g.GoldenSet.model_validate(
        real_set(real_article(text_sha256=g.sha256_file(extracted / "7.json")))
    )
    assert g.stale_articles(golden, tmp_path, {7: HASH}) == []
    (extracted / "7.json").write_bytes(b"extracted again, different")
    assert g.stale_articles(golden, tmp_path, {7: OTHER}) == [
        "article A001 (id 7): the original changed",
        "article A001 (id 7): the extracted text changed",
    ]
    assert g.stale_articles(golden, tmp_path, {}) == ["article A001 (id 7): not in the database"]


def test_golden_data_is_written_only_under_storage_golden(tmp_path: Path) -> None:
    assert (
        g.inside_golden_folder(tmp_path, tmp_path / "golden" / "x")
        == (tmp_path / "golden" / "x").resolve()
    )
    for outside in (tmp_path / "elsewhere", tmp_path / "golden" / ".." / "raw"):
        with pytest.raises(ValueError, match="only under"):
            g.inside_golden_folder(tmp_path, outside)


# --- Operator sheets ---


def manifest() -> g.Manifest:
    return g.Manifest(
        format=g.SHEET_FORMAT,
        created_on="2026-12-10",
        case_schema_version="case_schema#00000000",
        field_keys=["patient_age", "reported_term"],
        selection={"runs": [1], "seed": 28},
        articles=[
            g.SheetArticle(
                key=key,
                article_id=number,
                source="Invented source",
                title=title,
                url=f"https://journal.invalid/{number}",
                original_sha256=HASH,
                text_sha256=OTHER,
            )
            for key, number, title in (("A001", 1, "=HYPERLINK(1)"), ("A002", 2, "Caffè e salute"))
        ],
    )


def annotate(folder: Path, separator: str, encoding: str = "utf-8-sig", **rows: str) -> None:
    """What an operator saves from Excel or LibreOffice."""
    for name, body in rows.items():
        (folder / f"{name}.csv").write_bytes(body.replace(";", separator).encode(encoding))


ARTICLES = (
    "key;article_id;source;title;url;relevant;safety_information;cases;annotator;annotated_on;notes\r\n"
    'A001;1;s;t;u;sì;;1;Operator 1;10/12/2026;"two\nlines"\r\n'
    "A002;2;s;t;u;no;yes;0;Operator 1;2026-12-10;\r\n"
)
CASES = "article_key;case_key;patient_age;reported_term;notes\r\nA001;A001-C1;50 years;;\r\n"
DUPLICATES = "level;first;second;notes\r\n"


def test_sheets_open_in_italian_excel_and_neutralise_formulas(tmp_path: Path) -> None:
    folder = tmp_path / "golden" / "sheet"
    g.write_sheets(folder, manifest())
    raw = (folder / "articles.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # UTF-8 with BOM
    header, first, second = raw.decode("utf-8-sig").splitlines()
    assert header.startswith("key;article_id;source;title;url;relevant")
    assert ";'=HYPERLINK(1);" in first  # a title from a website never becomes a formula
    assert "Caffè e salute" in second
    assert (
        (folder / "cases.csv")
        .read_text(encoding="utf-8-sig")
        .startswith("article_key;case_key;patient_age;reported_term;notes")
    )
    with pytest.raises(FileExistsError):
        g.write_sheets(folder, manifest())  # never overwrites an annotation


@pytest.mark.parametrize("separator", [";", ","])
def test_annotated_sheets_become_a_golden_set(tmp_path: Path, separator: str) -> None:
    folder = tmp_path / "golden" / "sheet"
    g.write_sheets(folder, manifest())
    annotate(folder, separator, articles=ARTICLES, cases=CASES, duplicates=DUPLICATES)

    golden = g.read_sheets(folder)

    first, second = golden.articles
    assert (first.relevant, first.safety_information, second.relevant) == (True, False, False)
    assert second.safety_information and str(first.annotated_on) == "2026-12-10"
    assert first.cases[0].fields == {"patient_age": "50 years", "reported_term": None}
    assert (first.original_sha256, first.title, first.text) == (HASH, None, None)
    target = g.write_golden(folder, golden)
    assert g.load(target) == golden


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"articles": ARTICLES.replace("A002;2", "A002;9")}, "must stay as generated"),
        ({"articles": ARTICLES.replace(";no;", ";maybe;")}, "write yes or no"),
        ({"articles": ARTICLES.replace(";sì;;1;", ";sì;;3;")}, "cases.csv has 1 rows"),
        ({"cases": CASES.replace("A001;A001-C1", "A009;A001-C1")}, "unknown article"),
        ({"articles": ARTICLES.replace("10/12/2026", "next week")}, "is not YYYY-MM-DD"),
    ],
)
def test_a_sheet_with_mistakes_lists_them(tmp_path: Path, change: dict, message: str) -> None:
    folder = tmp_path / "golden" / "sheet"
    g.write_sheets(folder, manifest())
    annotate(
        folder, ";", **{"articles": ARTICLES, "cases": CASES, "duplicates": DUPLICATES} | change
    )
    with pytest.raises(ValueError, match=message):
        g.read_sheets(folder)


def test_a_sheet_not_saved_as_utf8_is_refused_with_what_to_do(tmp_path: Path) -> None:
    folder = tmp_path / "golden" / "sheet"
    g.write_sheets(folder, manifest())
    annotate(folder, ";", "cp1252", articles=ARTICLES, cases=CASES)  # "sì" in Windows-1252
    with pytest.raises(ValueError, match="save it again as 'CSV UTF-8'"):
        g.read_sheets(folder)


def test_errors_never_repeat_a_cell_value(tmp_path: Path) -> None:
    folder = tmp_path / "golden" / "sheet"
    g.write_sheets(folder, manifest())
    bad_key = CASES.replace("A001;A001-C1;50 years", "A001;bad key!;Secret Patient Name")
    annotate(folder, ";", articles=ARTICLES, cases=bad_key, duplicates=DUPLICATES)
    with pytest.raises(ValueError) as error:
        g.read_sheets(folder)
    assert "Secret Patient Name" not in str(error.value) and "bad key!" not in str(error.value)


# --- Metrics ---


def test_a_failed_call_is_not_judged_never_a_negative() -> None:
    golden = synthetic_set()
    predicted = {
        a.key: metrics.Prediction("relevant" if a.relevant else "discarded")
        for a in golden.articles
    }
    predicted["S07"] = metrics.Prediction(metrics.NOT_JUDGED)
    del predicted["S03"]
    result = metrics.screening(golden, predicted)
    assert (result["tp"], result["fn"], result["fp"], result["tn"]) == (3, 0, 0, 4)
    assert (result["not_judged_positive"], result["missing_positive"]) == (1, 1)
    assert result["sensitivity"] == 1.0  # measured on judged articles; the rest is shown apart
    assert metrics.screening(golden.model_copy(update={"articles": []}), {})["sensitivity"] is None


def test_cases_are_aligned_on_agreement_then_position() -> None:
    truth = [
        g.GoldenCase(key="t1", fields={"patient_age": "40 years", "patient_sex": "male"}),
        g.GoldenCase(key="t2", fields={"patient_age": "52 years", "patient_sex": "female"}),
    ]
    predicted = [
        {"patient_age": "52 Years", "patient_sex": " female"},
        {"patient_age": "40 years", "patient_sex": "male"},
        {"patient_age": "9 years"},
    ]
    assert metrics.align(truth, predicted) == [(0, 1), (1, 0), (None, 2)]
    assert metrics.align(truth, []) == [(0, None), (1, None)]


def test_pairs_and_threshold_proposals() -> None:
    a, b, c = (frozenset(p) for p in (("x", "y"), ("x", "z"), ("y", "z")))
    assert metrics.pairs({a, b}, {a, c}) == {
        "tp": 1,
        "fp": 1,
        "fn": 1,
        "precision": 0.5,
        "recall": 0.5,
    }
    table = calibrate.threshold_table([(0.95, True), (0.9, False), (0.8, True), (0.4, False)])
    assert [(r["threshold"], r["recall"], r["precision"]) for r in table] == [
        (0.95, 0.5, 1.0),
        (0.9, 0.5, 0.5),
        (0.8, 1.0, 2 / 3),
        (0.4, 1.0, 0.5),
    ]
    assert calibrate.propose(table, 1.0)["threshold"] == 0.8  # sensitivity first
    assert calibrate.propose(calibrate.threshold_table([(0.9, False)]), 1.0) is None


# --- Prompt regression (FakeLLM: no network) ---


def test_prompt_regression_measures_without_writing() -> None:
    golden = synthetic_set()
    work = prompt_regression.items(None, Path("unused"), golden)
    assert prompt_regression.dry_run(work)["articles"] == len(golden.articles)
    llm = GoldenLLM(golden)
    prompt = RenderedPrompt("Answer.", "screening@v2#00000000")

    report = prompt_regression.run("screening", golden, work, prompt, None, llm)

    assert report["outcomes"] == {"succeeded": 8, "unavailable": 1}
    assert report["tokens"] == {
        "input": 9 * TOKENS[0],
        "output": 9 * TOKENS[1],
        "calls_without_tokens": 0,
    }
    # No pre-filter here: S06 reaches the model too. S03 is missed, S07 not judged.
    assert report["screening"]["sensitivity"] == 0.75
    assert "Liver injury" not in json.dumps(report)  # never the model's reasons
