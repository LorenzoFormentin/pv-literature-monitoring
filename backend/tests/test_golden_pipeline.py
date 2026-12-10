"""End-to-end on the synthetic golden set (T28, plan 11, ADR 0030).

The whole search runs on PostgreSQL with simulated scraper, OCR and model: discover, fetch,
text, article dedup, pre-filter, screening, extraction. Then the plan 11 metrics are measured on
what the pipeline stored. The numbers are a synthetic baseline, never a calibration.
"""

from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from agent.case_schema import load_fields
from agent.case_similarity import load_policy as load_case_policy
from app import worker
from app.models import AuditEvent, IndexingJob
from evaluation import calibrate, metrics, sheets
from evaluation import golden as g
from tests import test_agent_search
from tests.golden_support import TOKENS, GoldenLLM, synthetic_set
from tests.test_agent_search import World, page

world = test_agent_search.world  # the same fixture: a whole search on PostgreSQL


def run_synthetic(world: World) -> tuple[dict[str, int], int]:
    golden = synthetic_set()
    for article in golden.articles:
        # S04 and S09 are the same study published twice: same DOI (a known duplicate).
        doi = {"doi": "10.0000/synthetic-s04"} if article.key in ("S04", "S09") else {}
        world.scraper.add("golden", article.key, " ".join(article.text), **doi)
    with world.deps.session() as db:
        fields = [(f.key, f.definition.derived_from) for f in load_fields(db).fields]
    llm = GoldenLLM(golden, fields)
    world.deps = replace(world.deps, llm=llm, screening_enabled=True, extraction_enabled=True)
    world.monkeypatch.setattr(worker, "_deps", lambda: world.deps)
    run = world.search()
    assert run.outcome == "succeeded"
    return {a.key: world.article(page(a.key)).id for a in golden.articles}, run.id


def test_the_synthetic_baseline_of_the_whole_pipeline(world: World) -> None:
    articles, run_id = run_synthetic(world)
    golden = synthetic_set()

    result = metrics.evaluate(world.db, golden, articles, "synthetic baseline")

    assert result["label"] == "synthetic baseline"
    screening = result["screening"]
    # S03 missed, S05 wrongly kept, S07 not judged (failed call: never a negative, ADR 0012).
    assert {k: screening[k] for k in ("tp", "fp", "fn", "tn")} == {
        "tp": 3,
        "fp": 1,
        "fn": 1,
        "tn": 3,
    }
    assert (screening["not_judged_positive"], screening["missing_positive"]) == (1, 0)
    assert (screening["sensitivity"], screening["precision"]) == (0.75, 0.75)
    extraction = result["extraction"]
    assert extraction["cases"] == {
        "truth": 6,
        "predicted": 4,
        "matched": 4,
        "missed": 2,
        "spurious": 0,
        "articles_with_right_count": 7,
    }
    sex = extraction["fields"]["patient_sex"]
    assert (sex["correct"], sex["wrong"], sex["accuracy"]) == (3, 1, 0.75)
    meddra = extraction["fields"]["meddra_preferred_term"]  # a proposal the annotation lacks
    assert (meddra["false_fill"], meddra["both_empty"], meddra["accuracy"]) == (1, 3, 0.0)
    assert extraction["fields"]["patient_age"]["accuracy"] == 1.0
    # Exact article dedup finds the DOI pair; case dedup ships inactive, so it finds nothing.
    assert result["deduplication"]["articles"] == {
        "tp": 1,
        "fp": 0,
        "fn": 0,
        "precision": 1.0,
        "recall": 1.0,
    }
    assert result["deduplication"]["cases"]["recall"] == 0.0

    report = metrics.operational(world.db, [run_id])
    assert report["model_calls_by_outcome"] == {
        "article.extracted:succeeded": 4,
        "article.screened:succeeded": 7,
        "article.screening_failed:unavailable": 1,
    }
    assert report["calls_without_tokens"] == 0 and report["too_long"] == 0
    assert report["per_article_input_tokens"]["total"] == 12 * TOKENS[0]
    assert report["articles_by_status"]["discarded"] == 1  # S06 names no product
    text = repr(report)
    for value in ("67 years", "liver injury", "Fictozen", "Title of"):
        assert value not in text  # counts only: safe to paste in a report


def test_token_counts_are_stored_in_the_existing_events(world: World) -> None:
    """ADR 0030: optional tokens in agent_details of the events that already exist."""
    _, run_id = run_synthetic(world)
    events = world.db.scalars(
        select(AuditEvent).where(
            AuditEvent.search_run_id == run_id,
            AuditEvent.action.in_(("article.screened", "article.extracted")),
        )
    ).all()
    assert events and all(
        (e.agent_details["input_tokens"], e.agent_details["output_tokens"]) == TOKENS
        for e in events
    )


class FakeQdrant:
    """Article vectors as fixed cosines between article ids: what Qdrant would answer."""

    dimensions = 3

    def __init__(self, cosines: dict[frozenset, float]) -> None:
        self.cosines = cosines
        self.asked: list[int] = []

    @contextmanager
    def article_reader(self):  # noqa: ANN201
        yield self

    def article_vector(self, point_id: int, revision: str) -> list[float]:
        self.asked.append(point_id)
        return [1.0, 0.0, 0.0]

    def article_scores(self, point_id: int, vector: list[float], targets: dict[int, str]):  # noqa: ANN201
        return {k: self.cosines.get(frozenset((point_id, k)), 0.1) for k in targets}, set()


def test_calibration_proposes_and_changes_nothing(world: World) -> None:
    articles, _ = run_synthetic(world)
    golden = synthetic_set().model_copy(update={"synthetic": False})
    # The calibration reads real ids: give the synthetic articles their ids for this test only.
    golden.articles = [
        a.model_copy(update={"article_id": articles[a.key]}) for a in golden.articles
    ]
    for key in ("S04", "S09", "S01"):
        profile = {
            "version": "article-index-v1",
            "space": "test-space",
            "model": "fake-embeddings",
            "dimensions": 3,
            "preprocessing": "article-text-v1",
            "composition": "title",
            "revision": f"r-{key}",
            "input_hash": "0" * 64,
        }
        job = world.db.scalar(select(IndexingJob).where(IndexingJob.article_id == articles[key]))
        if job is None:
            job = IndexingJob(article_id=articles[key])
            world.db.add(job)
        job.vector_profile, job.completed_at = profile, datetime.now(UTC)
    world.db.flush()
    before = {
        name: (calibrate.Path(calibrate.__file__).parents[1] / "agent" / name).read_bytes()
        for name in ("article_dedup_v1.json", "case_dedup_v1.json")
    }
    qdrant = FakeQdrant({frozenset((articles["S04"], articles["S09"])): 0.97})

    scored, problems = calibrate.article_scores(world.db, qdrant, golden)

    assert set(scored) == {"title_both"}
    assert sorted(scored["title_both"], reverse=True) == [(0.97, True), (0.1, False), (0.1, False)]
    assert len(problems) == len(golden.articles) - 3  # the others have no verified vector
    table = calibrate.threshold_table(scored["title_both"])
    assert calibrate.propose(table, 1.0) == {
        "threshold": 0.97,
        "tp": 1,
        "fp": 0,
        "fn": 0,
        "precision": 1.0,
        "recall": 1.0,
    }
    # Cases: the shipped policy has no weights, so no pair can be scored.
    rows, counts, problems = calibrate.case_scores(world.db, qdrant, golden, load_case_policy())
    assert rows == [] and problems  # no case vector: every case is reported, none is scored
    after = {
        name: (calibrate.Path(calibrate.__file__).parents[1] / "agent" / name).read_bytes()
        for name in before
    }
    assert after == before


def test_candidates_are_every_screened_article_and_a_sample_of_discards(world: World) -> None:
    articles, run_id = run_synthetic(world)
    storage = world.deps.storage_path
    args = sheets.argparse.Namespace(runs=[run_id], discarded=20, seed=28)

    result = sheets.select_command(world.db, storage, args)

    counts = (result["articles"], result["reached_screening"], result["discarded_sample"])
    assert counts == (9, 8, 1)
    folder = Path(result["folder"])
    assert folder.parent == (storage / "golden").resolve()
    written = g.Manifest.model_validate_json((folder / "manifest.json").read_bytes())
    # Neutral keys in id order: the sheet does not tell the operators what the system decided.
    assert [a.key for a in written.articles] == [f"A{n:03d}" for n in range(1, 10)]
    assert [a.article_id for a in written.articles] == sorted(articles.values())
    assert written.field_keys[0] == "patient_age" and len(written.field_keys) == 16
    rows = (folder / "articles.csv").read_text(encoding="utf-8-sig").splitlines()
    assert len(rows) == 10 and "screened" not in "".join(rows)
    # Once annotated (here: everything not relevant), the hashes still match the storage.
    annotated = [r.split(";") for r in rows]
    for row in annotated[1:]:
        row[5] = "no"
    (folder / "articles.csv").write_text(
        "\r\n".join(";".join(r) for r in annotated), encoding="utf-8-sig"
    )
    golden = g.read_sheets(folder)
    assert sheets.stale(world.db, storage, golden) == []
