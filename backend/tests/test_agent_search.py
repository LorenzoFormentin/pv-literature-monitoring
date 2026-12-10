"""A whole search on PostgreSQL: fake scraper and OCR, real checkpointer, the queue run by hand.

Rows are rolled back; checkpoints are written on their own connection and deleted at the end.
All journals, articles and products are invented.
"""

import hashlib
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fakes import FakeEmbeddings, FakeLLM
from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.orm import Session

from agent import article_dedup, case_extraction, graph, screening
from agent.article_dedup import Policy, Thresholds, requeue_comparison
from agent.article_similarity import process_comparison
from agent.criteria_registry import Criteria, Criterion
from agent.deps import Deps
from agent.indexing import MAX_ATTEMPTS, process_next, requeue_record
from agent.providers import Outcome
from app import search_runs, worker
from app.models import (
    Article,
    ArticleDedupJob,
    AuditEvent,
    Case,
    CaseField,
    CaseSchema,
    DuplicateCandidate,
    IndexingJob,
    Journal,
    Product,
    ScreeningResult,
    SearchRun,
    Source,
)
from app.ocr import Block, ExtractedText, OcrError
from app.qdrant_client import QdrantClient
from app.scraper_client import ArticleMetadata, Download, ScraperError, SourceRef, Toc
from app.search_runs import (
    close_interrupted_runs,
    create_run,
    expire_stale_runs,
    scheduled_run_due,
)

ARCHIVE = "https://journal.invalid/archive"
THIS_YEAR = datetime.now(UTC).year


def page(name: str) -> str:
    return f"https://journal.invalid/{name}"


class FakeScraper:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.issues: dict[str, list[str]] = {}  # newest first
        self.articles: dict[str, ArticleMetadata] = {}
        self.texts: dict[str, str] = {}  # document URL -> its text
        self.broken: set[str] = set()
        self.requests: list[str] = []

    def add(self, issue: str, name: str, text: str, year: int = THIS_YEAR, **fields: object) -> str:
        url = page(name)
        self.issues.setdefault(page(issue), []).append(url)
        fields = {"pdf_url": page(f"{name}.pdf")} | fields
        self.articles[url] = ArticleMetadata(
            title=f"Title of {name}", publication_year=year, **fields
        )
        self.texts[fields["pdf_url"] or url] = text
        return url

    def _ask(self, url: str) -> None:
        self.requests.append(url)
        if url in self.broken:
            raise ScraperError("502 Page not available")

    def toc(self, source: SourceRef, url: str) -> Toc:
        self._ask(url)
        if url == source.url:
            return Toc(consulted_url=url, issues=list(self.issues), articles=[])
        return Toc(consulted_url=url, issues=[], articles=self.issues[url])

    def article(self, source: SourceRef, url: str) -> ArticleMetadata:
        self._ask(url)
        return self.articles[url]

    def download(
        self, source: SourceRef, url: str, folder: str, year: int, article_id: int, kind: str
    ) -> Download:
        self._ask(url)
        relative = f"raw/{folder}/{year}/{article_id}.{kind}"
        target = self.root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        data = self.texts[url].encode()
        target.write_bytes(data)
        if kind == "html":
            target.with_suffix(".md").write_bytes(data)
        return Download(
            consulted_url=url,
            path=relative,
            sha256=hashlib.sha256(data).hexdigest(),
            size=len(data),
        )


class FakeOcr:
    """The "PDF" written by the fake scraper is the text itself."""

    def __init__(self) -> None:
        self.calls = 0
        self.error: str | None = None

    def extract(self, pdf: Path) -> ExtractedText:
        self.calls += 1
        if self.error:
            raise OcrError(self.error)
        return ExtractedText(
            engine="fake", blocks=[Block(index=0, label="text", text=pdf.read_text())]
        )


class World:
    def __init__(
        self, db: Session, deps: Deps, queue: list[tuple], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.db, self.deps, self.queue, self.monkeypatch = db, deps, queue, monkeypatch
        self.llm: FakeLLM = deps.llm
        self.scraper: FakeScraper = deps.scraper
        self.ocr: FakeOcr = deps.ocr
        self.source = Source(name=f"test {uuid4()}", url=ARCHIVE, adapter="ojs", active=True)
        db.add(self.source)
        db.add(Product(active_ingredient="examplamine", brand_names=["Fictozen"], synonyms=[]))
        db.commit()

    def enable_screening(
        self, *answers: dict | Outcome, extraction: bool = False, screening: bool = True
    ) -> FakeLLM:
        """From now on the stages are on and the model answers in this order."""
        self.llm = FakeLLM(*answers)
        self.deps = replace(
            self.deps, llm=self.llm, screening_enabled=screening, extraction_enabled=extraction
        )
        self.monkeypatch.setattr(worker, "_deps", lambda: self.deps)
        return self.llm

    def search(self) -> SearchRun:
        """One search from the queued job to its last task."""
        run = create_run(self.db, "manual", "superadmin")
        self.db.commit()
        worker.run_search(run.id)
        while self.queue:
            task, args = self.queue.pop(0)
            task(*args)
        self.db.refresh(run)
        return run

    def article(self, url: str) -> Article:
        self.db.expire_all()
        return self.db.scalars(select(Article).where(Article.url == url)).one()

    def actions(self, article: Article) -> list[str]:
        query = select(AuditEvent.action).where(AuditEvent.article_id == article.id)
        return list(self.db.scalars(query.order_by(AuditEvent.id)))

    def events(self, run: SearchRun, action: str) -> list[AuditEvent]:
        query = select(AuditEvent).where(
            AuditEvent.search_run_id == run.id, AuditEvent.action == action
        )
        return list(self.db.scalars(query.order_by(AuditEvent.id)))


@pytest.fixture
def world(
    engines: tuple[Engine, Engine], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[World]:
    with engines[1].connect() as connection:
        transaction = connection.begin()

        @contextmanager
        def session() -> Iterator[Session]:
            with Session(connection, join_transaction_mode="create_savepoint") as db:
                yield db

        queue: list[tuple] = []
        deps = Deps(session, FakeScraper(tmp_path), FakeOcr(), tmp_path, FakeLLM())
        monkeypatch.setattr(worker, "_deps", lambda: deps)
        monkeypatch.setattr(worker, "get_session", session)
        for task in (worker.process, worker.finish):
            monkeypatch.setattr(task, "delay", lambda *args, task=task: queue.append((task, args)))
        with session() as db:
            db.execute(update(SearchRun).values(finished_at=datetime.now(UTC)))
            db.execute(update(Source).values(active=False))
            db.execute(delete(Product))
            db.commit()
            world = World(db, deps, queue, monkeypatch)
            yield world
            ids = db.scalars(select(Article.id).where(Article.source_id == world.source.id)).all()
        transaction.rollback()
    with graph.checkpointer() as saver:
        for article_id in ids:
            saver.delete_thread(str(article_id))


def test_a_search_keeps_what_names_a_product(world: World) -> None:
    scraper = world.scraper
    journal = f"Journal of Examples {uuid4()}"
    named = scraper.add("new", "named", "A rash after Fictozen.", journal=journal)
    other = scraper.add("new", "other", "About something else.", journal=f" {journal.upper()} ")
    page_only = scraper.add("new", "page", "examplamine", pdf_url=None)

    run = world.search()

    assert run.outcome == "succeeded"
    assert run.counts == {
        "awaiting_duplicate_review": 0,
        "awaiting_clinical_review": 0,
        "sources": 1,
        "sources_failed": 0,
        "new_articles": 3,
        "selected": 2,
        "discarded": 1,
        "screening_enabled": 0,
        "screened_in": 0,
        "screened_out": 0,
        "screening_failed": 0,
        "awaiting_screening": 2,  # the search is not complete for them while the screening is off
        "extraction_enabled": 0,
        "cases_created": 0,
        "no_case_found": 0,
        "extraction_failed": 0,
        "awaiting_extraction": 0,
        "not_judged": 0,
    }
    article = world.article(named)
    assert article.status == "selected"
    assert article.storage_path == f"raw/source-{world.source.id}/{THIS_YEAR}/{article.id}.pdf"
    assert article.publication_date is None  # 31 December is used to compare, never stored
    assert world.actions(article) == [
        "article.fetched",
        "article.text_extracted",
        "article.dedup_checked",
        "article.dedup_checked",
        "article.selected",
    ]
    assert world.article(other).status == "discarded"
    assert world.article(page_only).storage_path.endswith(".html")
    assert world.article(other).journal_id == article.journal_id
    assert world.db.get(Journal, article.journal_id).name == journal

    judged = [*world.events(run, "article.selected"), *world.events(run, "article.discarded")]
    assert len({event.new_value["products_hash"] for event in judged}) == 1
    assert all(event.actor_type == "agent" and event.reason for event in judged)
    assert len(world.events(run, "article.discovered")) == 3
    [consulted] = world.events(run, "source.consulted")
    assert consulted.new_value["registered"] == 3
    world.db.refresh(world.source)
    assert world.source.last_check_result == "ok" and world.source.last_checked_at

    with graph.checkpointer() as saver:
        state = saver.get_tuple({"configurable": {"thread_id": str(article.id)}})
    assert state.checkpoint["channel_values"]["article_id"] == article.id

    # The next search finds nothing new and asks neither the articles nor their documents again.
    scraper.requests.clear()
    again = world.search()
    assert (again.counts["new_articles"], again.counts["selected"]) == (0, 0)
    assert scraper.requests == [ARCHIVE, page("new")]


def test_the_window_stops_after_two_old_issues(world: World) -> None:
    scraper = world.scraper
    scraper.add("supplement", "old-supplement", "x", year=2000)
    kept = scraper.add("new", "kept", "examplamine")
    scraper.add("old-1", "old-1", "x", year=2000)
    scraper.add("old-2", "old-2", "x", year=2000)
    scraper.add("old-3", "old-3", "x", year=2000)

    run = world.search()

    assert run.counts["new_articles"] == 1 and world.article(kept)
    assert page("old-2") in scraper.requests and page("old-3") not in scraper.requests
    assert world.events(run, "source.consulted")[0].new_value["out_of_window"] == 3


def test_the_crawler_limits_are_applied_and_recorded(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR 0030: depth is limited by environment variables, and the event says so."""
    monkeypatch.setenv("SEARCH_MAX_ARTICLES_PER_SOURCE", "2")
    for name in ("a", "b", "c"):
        world.scraper.add("new", name, "examplamine")

    run = world.search()

    assert run.counts["new_articles"] == 2
    assert world.events(run, "source.consulted")[0].new_value["limit_reached"] == "new articles"


def test_the_list_pages_limit_stops_the_crawl(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SEARCH_MAX_ISSUES_PER_SOURCE", "1")
    world.scraper.add("issue-1", "first", "examplamine")
    world.scraper.add("issue-2", "second", "examplamine")

    run = world.search()

    assert page("issue-2") not in world.scraper.requests
    assert world.events(run, "source.consulted")[0].new_value["limit_reached"] == "list pages"


def test_a_failed_download_is_recorded_and_tried_again(world: World) -> None:
    url = world.scraper.add("new", "flaky", "examplamine")
    world.scraper.broken.add(page("flaky.pdf"))

    run = world.search()

    assert run.outcome == "succeeded"
    assert (run.counts["selected"], run.counts["not_judged"]) == (0, 1)
    article = world.article(url)
    assert article.status == "fetch_failed"
    [failed] = world.events(run, "article.fetch_failed")
    assert (failed.article_id, failed.actor_type) == (article.id, "agent")
    assert failed.reason == "502 Page not available"
    assert world.ocr.calls == 0
    assert world.events(run, "article.dedup_checked") == []

    world.scraper.broken.clear()
    again = world.search()  # the metadata is read again to learn where the PDF is
    assert (again.counts["selected"], again.counts["not_judged"]) == (1, 0)
    assert world.article(url).status == "selected"


def test_a_failed_extraction_does_not_download_again(world: World) -> None:
    url = world.scraper.add("new", "scan", "examplamine")
    world.ocr.error = "OCR service unreachable"

    run = world.search()

    assert world.article(url).status == "text_extraction_failed"
    assert world.events(run, "article.dedup_checked") == []
    assert (run.counts["discarded"], run.counts["not_judged"]) == (0, 1)

    world.ocr.error = None
    world.scraper.requests.clear()
    assert world.search().counts["selected"] == 1
    assert page("scan.pdf") not in world.scraper.requests


def test_a_search_without_products_contacts_nobody(world: World) -> None:
    world.scraper.add("new", "any", "examplamine")
    world.db.execute(delete(Product))
    world.db.commit()

    run = world.search()

    assert run.outcome == "failed"
    assert world.scraper.requests == []
    [completed] = world.events(run, "search_run.completed")
    assert completed.reason == "No monitored products are configured"


def test_a_search_with_no_reachable_source_fails(world: World) -> None:
    world.scraper.broken.add(ARCHIVE)

    run = world.search()

    assert (run.outcome, run.counts["sources_failed"]) == ("failed", 1)
    [consulted] = world.events(run, "source.consulted")
    assert consulted.new_value["outcome"] == "failed"
    world.db.refresh(world.source)
    assert world.source.last_check_result == "failed: 502 Page not available"


def test_a_restarted_worker_closes_the_open_run_and_its_jobs_do_nothing(world: World) -> None:
    url = world.scraper.add("new", "pending", "examplamine")
    run = create_run(world.db, "scheduled", None)
    world.db.commit()
    worker.run_search(run.id)

    close_interrupted_runs(world.db)
    world.db.commit()
    while world.queue:
        task, args = world.queue.pop(0)
        task(*args)

    world.db.refresh(run)
    assert run.outcome == "interrupted"
    assert world.article(url).status == "discovered"
    assert scheduled_run_due(world.db)  # an interrupted search does not count as done
    assert world.search().counts["selected"] == 1


def test_a_run_is_stale_only_without_progress(world: World) -> None:
    run = create_run(world.db, "manual", "superadmin")
    run.started_at = datetime.now(UTC) - timedelta(hours=30)
    world.db.commit()

    expire_stale_runs(world.db)  # its start event is recent: progress
    assert run.finished_at is None


def test_a_run_without_progress_is_closed(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    run = create_run(world.db, "manual", "superadmin")
    world.db.commit()
    monkeypatch.setattr(search_runs, "STALE_AFTER", timedelta(seconds=-60))

    expire_stale_runs(world.db)

    assert run.outcome == "failed"
    [completed] = world.events(run, "search_run.completed")
    assert completed.reason.startswith("No progress for")


def test_an_article_whose_job_crashed_is_taken_again(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The thread stops in the middle of the graph; the next search starts it from the beginning."""
    url = world.scraper.add("new", "crash", "examplamine")

    def broken(*_: object) -> None:
        raise RuntimeError("boom")

    with monkeypatch.context() as patch:
        patch.setattr(graph, "find_products", broken)
        with pytest.raises(RuntimeError):
            world.search()
    task, args = world.queue.pop(0)
    task(*args)  # the last task of the run still closes it
    assert world.article(url).status == "text_extracted"

    assert world.search().counts["selected"] == 1
    assert world.ocr.calls == 1


# --- llm_screening (T15, ADR 0014). The model is FakeLLM: no network. ---

RELEVANT = {"decision": "relevant", "reason": "Reports a rash.", "excluded_by": [], "passages": []}
NOT_RELEVANT = {
    "decision": "not_relevant",
    "reason": "No event.",
    "excluded_by": [],
    "passages": [],
}


def test_screening_waits_while_it_is_not_enabled_and_then_judges(world: World) -> None:
    url = world.scraper.add("new", "waiting", "A rash after Fictozen.")
    first = world.search()
    assert world.llm.calls == []
    assert world.article(url).status == "selected"
    assert (first.counts["screening_enabled"], first.counts["awaiting_screening"]) == (0, 1)

    # Nothing is done again for it: no checkpoint, no event, no task.
    events_before = world.actions(world.article(url))
    world.search()
    assert world.actions(world.article(url)) == events_before

    llm = world.enable_screening(RELEVANT)
    run = world.search()

    article = world.article(url)
    assert article.status == "screened_in" and len(llm.calls) == 1
    assert world.actions(article) == [
        "article.fetched",
        "article.text_extracted",
        "article.dedup_checked",
        "article.dedup_checked",
        "article.selected",
        "article.dedup_checked",
        "article.screened",
    ]
    assert world.ocr.calls == 1  # the text was not read again
    assert (run.counts["screened_in"], run.counts["awaiting_screening"]) == (1, 0)


def test_screening_records_the_judgement_with_its_versions(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    criteria = Criteria("v9#test", [Criterion(id="no-reviews", text="Narrative reviews.")])
    monkeypatch.setattr(screening, "active_criteria", lambda db: criteria)
    urls = [world.scraper.add("new", name, "Fictozen in a trial.") for name in ("a", "b", "c")]
    llm = world.enable_screening(
        RELEVANT | {"passages": [{"block_index": 0}, {"block_index": 99}]},
        NOT_RELEVANT,
        {
            "decision": "excluded",
            "reason": "A review.",
            "excluded_by": ["no-reviews"],
            "passages": [],
        },
    )

    run = world.search()

    a, b, c = (world.article(url) for url in urls)
    assert [x.status for x in (a, b, c)] == ["screened_in", "screened_out", "screened_out"]
    assert (run.counts["screened_in"], run.counts["screened_out"]) == (1, 2)
    prompt, input_text = llm.calls[0]
    assert "- no-reviews: Narrative reviews." in prompt.instructions
    assert "examplamine" in prompt.instructions and prompt.version.startswith("screening@v2#")
    assert input_text.startswith("Title: Title of a") and "[0] Fictozen in a trial." in input_text
    rows = {r.article_id: r for r in world.db.scalars(select(ScreeningResult))}
    assert rows[a.id].passages == [{"block_index": 0, "locations": []}]  # 99 does not exist
    assert (rows[c.id].excluded_by, rows[c.id].criteria_version) == (["no-reviews"], "v9#test")
    [event] = [e for e in world.events(run, "article.screened") if e.article_id == c.id]
    assert event.reason == "A review." and event.actor_type == "agent"
    assert event.new_value["criteria_version"] == "v9#test"
    assert event.new_value["screening_result_id"] == rows[c.id].id
    assert {"model", "prompt_version", "duration_ms", "outcome"} <= set(event.agent_details)
    assert event.agent_details["outcome"] == "succeeded"


def test_safety_information_without_a_case_is_only_in_the_activity_log(world: World) -> None:
    """ADR 0029: no case is created; the decision is on the audit event the log shows."""
    url = world.scraper.add("new", "recall", "Fictozen recalled.")
    world.enable_screening(
        {
            "decision": "safety_information",
            "reason": "A recall notice.",
            "excluded_by": [],
            "passages": [],
        }
    )

    run = world.search()

    assert world.article(url).status == "screened_out"
    [event] = world.events(run, "article.screened")
    assert event.new_value["decision"] == "safety_information"
    assert event.reason == "A recall notice."


def test_the_next_search_starts_where_the_last_succeeded_one_began(world: World) -> None:
    from agent.discover import last_search_start

    assert last_search_start(world.db) is None
    empty = SearchRun(
        trigger="manual", outcome="succeeded", source_ids=[], finished_at=datetime.now(UTC)
    )  # no source was read
    world.db.add(empty)
    world.db.commit()
    assert last_search_start(world.db) is None
    world.scraper.add("new", "first", "Fictozen.")
    run = world.search()
    assert run.outcome == "succeeded"
    assert last_search_start(world.db) == run.started_at.date()


def test_only_a_limited_number_of_articles_is_screened_per_search(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR 0031: the others wait, still selected, for the next search."""
    monkeypatch.setenv("SCREENING_MAX_ARTICLES_PER_SEARCH", "1")
    urls = [world.scraper.add("new", name, "Fictozen in a trial.") for name in ("a", "b")]
    llm = world.enable_screening(RELEVANT, RELEVANT)

    run = world.search()

    assert len(llm.calls) == 1
    assert sorted(world.article(url).status for url in urls) == ["screened_in", "selected"]
    assert run.counts["screened_in"] == 1


@pytest.mark.parametrize(
    "outcome", [o for o in Outcome if o not in (Outcome.SUCCEEDED, Outcome.TOO_LONG)]
)
def test_a_call_that_did_not_judge_leaves_the_article_not_judged(
    world: World, outcome: Outcome
) -> None:
    url = world.scraper.add("new", "blocked", "Fictozen and a rash.")
    world.enable_screening(outcome)

    run = world.search()

    assert world.article(url).status == "screening_failed"
    assert world.db.scalars(select(ScreeningResult)).all() == []
    [failed] = world.events(run, "article.screening_failed")
    assert failed.reason.startswith(f"{outcome}:")
    assert failed.agent_details["outcome"] == outcome and failed.new_value["criteria_version"]
    assert world.events(run, "article.screened") == []
    assert (run.counts["screening_failed"], run.counts["not_judged"]) == (1, 1)

    world.enable_screening(RELEVANT)  # the next search tries again
    assert world.search().counts["screened_in"] == 1
    assert world.article(url).status == "screened_in"


def test_a_text_over_the_limit_is_not_sent(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    url = world.scraper.add("new", "long", "Fictozen " * 50)
    llm = world.enable_screening()  # no answer: a call would fail the test
    monkeypatch.setattr(screening, "MAX_INPUT_CHARACTERS", 100)

    run = world.search()

    assert llm.calls == [] and world.article(url).status == "screening_failed"
    [failed] = world.events(run, "article.screening_failed")
    assert failed.agent_details["outcome"] == "too_long" and failed.agent_details["input_hash"]
    assert failed.reason.startswith("too_long:")


def test_a_criterion_that_does_not_exist_is_not_a_judgement(world: World) -> None:
    url = world.scraper.add("new", "odd", "Fictozen and a rash.")
    world.enable_screening(
        {"decision": "excluded", "reason": "x", "excluded_by": ["nope"], "passages": []}
    )

    run = world.search()

    assert world.article(url).status == "screening_failed"
    [failed] = world.events(run, "article.screening_failed")
    assert failed.reason == "invalid_output: unknown criteria ['nope']"


def test_a_search_does_not_start_with_unreadable_criteria(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.scraper.add("new", "any", "Fictozen")
    world.enable_screening()

    def unreadable(db: Session) -> None:
        raise FileNotFoundError("v7.json")

    monkeypatch.setattr(screening, "check_ready", unreadable)
    run = world.search()

    assert run.outcome == "failed" and world.scraper.requests == []
    [completed] = world.events(run, "search_run.completed")
    assert completed.reason.startswith("The screening cannot start: FileNotFoundError")


# --- case_extraction (T16, ADR 0015). The model is FakeLLM: no network. ---

SECRET = "A 67-year-old woman developed liver injury after Fictozen and was admitted to hospital."


# The seriousness is always decided and rests on the reported term (ADR 0027).
ALWAYS = {"reported_term": ("liver injury", [0]), "seriousness": ("not_serious", [])}


def case(world: World, **given: tuple[str, list[int]]) -> dict:
    """One case, as the model answers: every field of the schema, empty unless given."""
    given = ALWAYS | given
    keys = world.db.scalars(select(CaseSchema.field_key).order_by(CaseSchema.id)).all()
    return {
        "fields": [
            {"key": k, "value": given[k][0], "passages": given[k][1]}
            if k in given
            else {"key": k, "value": None, "passages": []}
            for k in keys
        ]
    }


FULL = {
    "patient_age": ("67 years", [0]),
    "patient_sex": ("woman", [0]),
    "reported_term": ("liver injury", [0]),
    "meddra_preferred_term": ("Drug-induced liver injury", []),
    "seriousness": ("other_serious", []),
    "seriousness_criterion": ("admitted to hospital", []),
}


def audit_text(world: World, run: SearchRun) -> str:
    rows = world.db.scalars(select(AuditEvent).where(AuditEvent.search_run_id == run.id))
    return json.dumps([[e.new_value, e.old_value, e.reason, e.agent_details] for e in rows])


def test_cases_are_created_with_their_passages_and_no_values_in_the_audit(world: World) -> None:
    url = world.scraper.add("new", "cases", SECRET)
    world.enable_screening(
        RELEVANT,
        {"cases": [case(world, **FULL), case(world, patient_age=("40 years", [0]))]},
        extraction=True,
    )

    run = world.search()

    article = world.article(url)
    assert article.status == "cases_created"
    cases = world.db.scalars(
        select(Case).where(Case.article_id == article.id).order_by(Case.id)
    ).all()
    assert [(c.type, c.status, c.priority) for c in cases] == [
        ("possible_adverse_case", "to_be_reviewed", None),  # the priority is computed when read
        ("possible_adverse_case", "to_be_reviewed", None),
    ]
    assert [c.seriousness for c in cases] == ["other_serious", "not_serious"]
    first = cases[0]
    assert first.day_zero == article.discovered_at.astimezone(UTC).date()  # UTC, ADR 0015
    assert (first.seriousness, first.seriousness_criterion) == (
        "other_serious",
        "admitted to hospital",
    )
    rows = {
        key: row
        for row, key in world.db.execute(
            select(CaseField, CaseSchema.field_key)
            .join(CaseSchema, CaseSchema.id == CaseField.field_id)
            .where(CaseField.case_id == first.id)
        )
    }
    assert len(rows) == 16
    assert rows["patient_age"].ai_value == "67 years"
    assert rows["patient_age"].passage == [{"block_index": 0, "text": SECRET, "locations": []}]
    # The MedDRA term is a proposal: it rests on the passage of the reported term.
    assert rows["meddra_preferred_term"].passage == rows["reported_term"].passage
    assert (rows["dose"].ai_value, rows["dose"].passage) == (None, None)
    assert rows["dose"].model == "fake-llm"
    assert rows["dose"].prompt_version.startswith("case_extraction@v2#")

    created = world.events(run, "case.created")
    assert len(created) == 2 and {e.case_id for e in created} == {c.id for c in cases}
    assert created[0].new_value["schema_version"].startswith("case_schema#")
    assert created[0].new_value["rules_version"].startswith("v2#")
    assert (created[0].new_value["fields"], created[0].new_value["filled"]) == (16, 6)
    assert created[0].new_value["proposed"] == 3 and "priority" not in created[0].new_value
    [extracted] = world.events(run, "article.extracted")
    assert extracted.new_value["cases"] == 2 and extracted.agent_details["outcome"] == "succeeded"
    trail = audit_text(world, run)  # patient data never reaches the append-only trail
    for value in ("67 years", "liver injury", "Drug-induced", "admitted to hospital", "woman"):
        assert value not in trail
    assert (run.counts["cases_created"], run.counts["awaiting_extraction"]) == (2, 0)

    world.enable_screening(extraction=True)  # no answer: a call would fail the test
    assert world.search().counts["cases_created"] == 0
    assert len(world.db.scalars(select(Case).where(Case.article_id == article.id)).all()) == 2


@pytest.mark.parametrize("fault", [None, "before_interrupt", "after_resume"])
def test_clinical_article_pause_waits_for_each_case_after_run_closure(
    world: World, fault: str | None
) -> None:
    from agent import duplicate_pause
    from app.clinical_decisions import Rejection, reject_case
    from app.models import DuplicatePause

    url = world.scraper.add("issue", "clinical", SECRET)
    world.enable_screening(
        RELEVANT,
        {"cases": [case(world, **FULL), case(world, patient_age=("40 years", [0]))]},
        extraction=True,
    )
    world.deps = replace(world.deps, clinical_review_enabled=True)
    if fault == "before_interrupt":
        prepare = graph.prepare_clinical_pause

        def interrupt_preparation(*args):
            assert prepare(*args) is not None
            raise RuntimeError("Synthetic failure after clinical cohort commit")

        with world.monkeypatch.context() as patch:
            patch.setattr(graph, "prepare_clinical_pause", interrupt_preparation)
            with pytest.raises(RuntimeError, match="clinical cohort commit"):
                world.search()
        graph.resume_duplicate_review(world.deps)
        task, args = world.queue.pop(0)
        task(*args)
        run = world.db.get_one(SearchRun, args[0])
        world.db.refresh(run)
    else:
        run = world.search()
    article = world.article(url)
    pause = world.db.scalar(graph.active_pause(article.id, "clinical"))
    assert pause is not None
    pause_id = pause.id
    assert pause.state == "waiting"
    assert run.finished_at is not None
    assert run.counts["awaiting_clinical_review"] == 1
    cases = world.db.scalars(select(Case.id).where(Case.article_id == article.id)).all()
    assert len(cases) == 2
    for index, case_id in enumerate(cases):
        reject_case(
            world.db,
            case_id,
            "user",
            uuid4().hex,
            Rejection(expected_version=0, reason="Synthetic decision"),
        )
        world.db.commit()
        if index == 1 and fault == "after_resume":
            update_checkpoint = duplicate_pause.update_checkpoint

            def suspend_finalization(
                session, generation, lease, snapshot, original=update_checkpoint
            ):
                if snapshot.values.get("resumed_clinical_pause_id") == generation:
                    raise RuntimeError("Synthetic failure after clinical resume")
                return original(session, generation, lease, snapshot)

            with world.monkeypatch.context() as patch:
                patch.setattr(duplicate_pause, "update_checkpoint", suspend_finalization)
                graph.resume_duplicate_review(world.deps)
            world.db.expire_all()
            pending = world.db.get_one(DuplicatePause, pause_id)
            assert pending.completed_at is None and pending.diagnostic == "RuntimeError"
            pending.available_at = world.db.scalar(select(func.clock_timestamp()))
            world.db.commit()
        graph.resume_duplicate_review(world.deps)
        world.db.expire_all()
        assert world.db.get_one(DuplicatePause, pause_id).state == (
            "waiting" if index == 0 else "resumed"
        )


def test_new_searches_leave_clinical_threads_to_resume_worker(world: World) -> None:
    from app.clinical_decisions import Rejection, reject_case
    from app.models import DuplicatePause

    url = world.scraper.add("issue", "clinical-next-run", SECRET)
    world.enable_screening(RELEVANT, {"cases": [case(world, **FULL)]}, extraction=True)
    world.deps = replace(world.deps, clinical_review_enabled=True)
    original = world.search()
    article = world.article(url)
    article_id = article.id
    case_id = world.db.scalar(select(Case.id).where(Case.article_id == article_id))
    pause_id = world.db.scalars(graph.active_pause(article_id, "clinical")).one().id
    config = {"configurable": {"thread_id": str(article_id)}}

    def checkpoint():
        with graph.checkpointer() as saver:
            return graph.build_graph(world.deps).compile(checkpointer=saver).get_state(config)

    paused = checkpoint()
    assert original.outcome == "succeeded" and original.finished_at is not None
    assert original.counts["awaiting_clinical_review"] == 1
    recent = original.id
    for phase in ("waiting", "failed", "due", "resumed"):
        if phase == "failed":
            pause = world.db.get_one(DuplicatePause, pause_id)
            pause.state, pause.diagnostic, pause.available_at = "failed", "attempts_exhausted", None
            world.db.commit()
        if phase == "due":
            reject_case(
                world.db,
                case_id,
                "user",
                uuid4().hex,
                Rejection(expected_version=0, reason="Synthetic decision"),
            )
            pause = world.db.get_one(DuplicatePause, pause_id)
            pause.state = "recovering"
            pause.available_at = world.db.scalar(select(func.clock_timestamp()))
            world.db.commit()
        if phase == "resumed":
            graph.resume_duplicate_review(world.deps)
            paused = checkpoint()
            assert paused.values["resumed_clinical_pause_id"] == pause_id
            assert not paused.next and not paused.interrupts
        subsequent = world.search()
        assert subsequent.id > recent and subsequent.outcome == "succeeded"
        assert subsequent.finished_at is not None
        assert checkpoint().config == paused.config
        recent = subsequent.id


def test_the_seriousness_is_stored_and_the_priority_is_not(world: World) -> None:
    url = world.scraper.add("new", "seriousness", SECRET)
    world.enable_screening(
        RELEVANT,
        {
            "cases": [
                case(world, seriousness=("fatal_life_threatening", [])),
                case(world, seriousness=("other_serious", [])),
                case(world),
            ]
        },
        extraction=True,
    )
    world.search()
    cases = world.db.scalars(
        select(Case).where(Case.article_id == world.article(url).id).order_by(Case.id)
    ).all()
    assert [(c.seriousness, c.priority) for c in cases] == [
        ("fatal_life_threatening", None),
        ("other_serious", None),
        ("not_serious", None),
    ]


def test_an_answer_without_a_seriousness_is_not_trusted(world: World) -> None:
    url = world.scraper.add("new", "no-seriousness", SECRET)
    world.enable_screening(
        RELEVANT, {"cases": [case(world, seriousness=(None, []))]}, extraction=True
    )

    run = world.search()

    assert world.article(url).status == "extraction_failed"
    assert world.db.scalars(select(Case)).all() == []
    [failed] = world.events(run, "article.extraction_failed")
    assert "seriousness is always decided" in failed.reason


def test_extraction_waits_until_both_stages_are_enabled(world: World) -> None:
    url = world.scraper.add("new", "waiting-cases", SECRET)
    llm = world.enable_screening(RELEVANT)  # screening only

    run = world.search()

    assert world.article(url).status == "screened_in" and len(llm.calls) == 1
    assert (run.counts["extraction_enabled"], run.counts["awaiting_extraction"]) == (0, 1)
    # The extraction alone, without the screening, sends nothing either.
    llm = world.enable_screening(screening=False, extraction=True)
    assert world.search().counts["extraction_enabled"] == 0 and llm.calls == []

    llm = world.enable_screening({"cases": [case(world, **FULL)]}, extraction=True)
    run = world.search()
    assert (
        world.article(url).status == "cases_created" and len(llm.calls) == 1
    )  # not screened again
    assert world.ocr.calls == 1
    assert (run.counts["cases_created"], run.counts["awaiting_extraction"]) == (1, 0)


def test_no_case_found_is_a_result_not_a_discard(world: World) -> None:
    url = world.scraper.add("new", "aggregate", "Fictozen caused a rash in 12% of the group.")
    world.enable_screening(RELEVANT, {"cases": []}, extraction=True)

    run = world.search()

    assert world.article(url).status == "no_case_found"
    [extracted] = world.events(run, "article.extracted")
    assert extracted.new_value["cases"] == 0
    assert (run.counts["no_case_found"], run.counts["cases_created"]) == (1, 0)
    assert world.db.scalars(select(Case)).all() == []
    world.enable_screening(extraction=True)
    world.search()  # final: nothing is sent again


@pytest.mark.parametrize(
    "outcome", [o for o in Outcome if o not in (Outcome.SUCCEEDED, Outcome.TOO_LONG)]
)
def test_an_extraction_that_did_not_succeed_is_tried_again(world: World, outcome: Outcome) -> None:
    url = world.scraper.add("new", "retry", SECRET)
    world.enable_screening(RELEVANT, outcome, extraction=True)

    run = world.search()

    assert world.article(url).status == "extraction_failed"
    assert world.db.scalars(select(Case)).all() == []
    [failed] = world.events(run, "article.extraction_failed")
    assert failed.reason.startswith(f"{outcome}:") and failed.new_value["schema_version"]
    assert (run.counts["extraction_failed"], run.counts["not_judged"]) == (1, 1)

    world.enable_screening({"cases": [case(world, **FULL)]}, extraction=True)
    assert world.search().counts["cases_created"] == 1
    assert world.article(url).status == "cases_created"


def test_a_text_over_the_limit_is_not_sent_for_extraction(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = world.scraper.add("new", "long-cases", "Fictozen " * 50)
    world.enable_screening(RELEVANT)
    world.search()
    llm = world.enable_screening(extraction=True)  # no answer
    monkeypatch.setattr(screening, "MAX_INPUT_CHARACTERS", 100)

    run = world.search()

    assert llm.calls == [] and world.article(url).status == "extraction_failed"
    [failed] = world.events(run, "article.extraction_failed")
    assert failed.agent_details["outcome"] == "too_long" and failed.reason.startswith("too_long:")


def broken(world: World, how: str) -> dict:
    answer = case(world, **FULL)
    fields = answer["fields"]
    if how == "no passage":
        fields[0]["passages"] = []
    elif how == "unknown passage":
        fields[0]["passages"] = [99]
    elif how == "missing key":
        fields.pop(3)
    elif how == "unknown key":
        fields[3]["key"] = "invented"
    elif how == "duplicate key":
        fields[3]["key"] = fields[2]["key"]
    elif how == "closed value":
        fields[12]["value"] = "maybe"
    elif how == "proposal without source":
        next(f for f in fields if f["key"] == "reported_term").update(value=None, passages=[])
    return {"cases": [answer]}


@pytest.mark.parametrize(
    "how",
    [
        "no passage",
        "unknown passage",
        "missing key",
        "unknown key",
        "duplicate key",
        "closed value",
        "proposal without source",
    ],
)
def test_an_answer_that_cannot_be_trusted_creates_no_case(world: World, how: str) -> None:
    url = world.scraper.add("new", "odd-cases", SECRET)
    world.enable_screening(RELEVANT, broken(world, how), extraction=True)

    run = world.search()

    assert world.article(url).status == "extraction_failed"
    assert world.db.scalars(select(Case)).all() == []
    [failed] = world.events(run, "article.extraction_failed")
    assert failed.reason.startswith("invalid_output: case 1:")
    assert "67 years" not in failed.reason and "maybe" not in failed.reason


def test_a_field_switched_off_leaves_the_schema_and_the_version(world: World) -> None:
    url = world.scraper.add("new", "no-route", SECRET)
    route = world.db.scalars(select(CaseSchema).where(CaseSchema.field_key == "route")).one()
    route.definition = route.definition | {"active": False}
    world.db.commit()
    llm = world.enable_screening(
        RELEVANT, {"cases": [case_without(world, "route")]}, extraction=True
    )

    run = world.search()

    assert world.article(url).status == "cases_created"
    assert "- route" not in llm.calls[1][0].instructions
    [created] = world.events(run, "case.created")
    assert created.new_value["fields"] == 15


def case_without(world: World, key: str) -> dict:
    answer = case(world, **FULL)
    answer["fields"] = [f for f in answer["fields"] if f["key"] != key]
    return answer


def test_a_search_does_not_start_with_an_unusable_schema(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.scraper.add("new", "any-cases", "Fictozen")
    world.enable_screening(extraction=True)

    def unusable(db: Session) -> None:
        raise ValueError("The case schema has no active field")

    monkeypatch.setattr(case_extraction, "check_ready", unusable)
    run = world.search()

    assert run.outcome == "failed" and world.scraper.requests == []
    [completed] = world.events(run, "search_run.completed")
    assert completed.reason.startswith("The screening cannot start: ValueError")


def test_indexing_recovers_after_graph_completion(world: World) -> None:
    with_abstract = world.scraper.add(
        "new", "with-abstract", "Fictozen rash in two patients.", abstract="Invented summary"
    )
    title_only = world.scraper.add("new", "title-only", "Fictozen aggregate results.")
    world.enable_screening(
        RELEVANT,
        {
            "cases": [
                case(
                    world,
                    active_substance=("Fictozen", [0]),
                    reported_term=("rash", [0]),
                    patient_age=("6 months", [0]),
                ),
                case(world, reported_term=("rash", [0])),
            ]
        },
        RELEVANT,
        {"cases": []},
        extraction=True,
    )
    run = world.search()
    first, second = world.article(with_abstract), world.article(title_only)
    assert (first.status, second.status) == ("cases_created", "no_case_found")
    assert (first.abstract, second.abstract) == ("Invented summary", None)
    cases = list(world.db.scalars(select(Case).order_by(Case.id)))
    assert len(cases) == 2 and all(row.article_id == first.id for row in cases)
    assert len(world.db.scalars(select(IndexingJob)).all()) == 4

    embeddings = FakeEmbeddings()
    real_url = os.getenv("TEST_QDRANT_URL")
    collections = {}
    points = {"articles": {}, "cases": {}}
    fail_writes = True
    transient_article_id = None

    def qdrant(request: httpx.Request) -> httpx.Response:
        nonlocal transient_article_id
        _, _, collection, *route = request.url.path.split("/")
        if route:
            assert request.url.params["wait"] == "true"
            if fail_writes:
                return httpx.Response(503)
            [point] = json.loads(request.content)["points"]
            if collection == "articles" and point["id"] == transient_article_id:
                transient_article_id = None
                return httpx.Response(503)
            points[collection][point["id"]] = point
        if real_url:
            with httpx.Client(timeout=5, trust_env=False) as client:
                return client.send(request)
        if route:
            return httpx.Response(200, json={"status": "ok", "result": {"status": "completed"}})
        if request.method == "PUT":
            collections[collection] = json.loads(request.content)["vectors"]
            return httpx.Response(200, json={"status": "ok", "result": True})
        if collection not in collections:
            return httpx.Response(404)
        return httpx.Response(
            200,
            json={
                "result": {"config": {"params": {"vectors": collections[collection]}}},
            },
        )

    client = QdrantClient(
        real_url or "http://qdrant.test", 8, transport=httpx.MockTransport(qdrant)
    )

    def due_again() -> None:
        world.db.execute(update(IndexingJob).values(available_at=datetime.now(UTC)))
        world.db.commit()
        world.db.expire_all()

    first_job = select(IndexingJob).order_by(IndexingJob.id).limit(1)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        assert process_next(world.deps.session, embeddings, client)
        world.db.expire_all()
        job = world.db.scalar(first_job)
        assert job.attempts == attempt
        assert job.completed_at is None and job.last_error == "qdrant_http_503"
        # Run only this job until its retry budget is exhausted.
        world.db.execute(
            update(IndexingJob).values(available_at=datetime.now(UTC) + timedelta(days=1))
        )
        job.available_at = datetime.now(UTC)
        world.db.commit()
    assert not process_next(world.deps.session, embeddings, client)
    assert len(world.events(run, "article.index_failed")) == MAX_ATTEMPTS

    fail_writes = False
    transient_article_id = second.id
    due_again()
    with world.deps.session() as db:
        requeue_record(db, "articles", first.id, world.deps.storage_path)
        db.commit()
    for _ in range(4):
        assert process_next(world.deps.session, embeddings, client)
    assert not process_next(world.deps.session, embeddings, client)
    due_again()
    assert process_next(world.deps.session, embeddings, client)
    assert not process_next(world.deps.session, embeddings, client)
    world.db.expire_all()
    recovered = world.db.scalar(select(IndexingJob).where(IndexingJob.article_id == second.id))
    assert recovered.attempts == 2 and recovered.completed_at is not None
    assert set(points["articles"]) == {first.id, second.id}
    assert set(points["cases"]) == {row.id for row in cases}
    for article_id, description, has_abstract in (
        (first.id, "Title of with-abstract\n\nInvented summary", True),
        (second.id, "Title of title-only", False),
    ):
        point = points["articles"][article_id]
        assert point["payload"]["has_abstract"] == has_abstract
        assert point["vector"] == embeddings.embed([description]).vectors[0]
    point = points["cases"][cases[0].id]
    assert point["payload"]["patient_age"] == "6 months"
    assert point["payload"]["patient_sex"] is None
    assert (
        point["vector"]
        == embeddings.embed(
            ["Active substance: Fictozen\nReported event: rash\nAge: 6 months"]
        ).vectors[0]
    )

    # An article indexed before its job was tracked can be queued from the saved text.
    world.db.execute(delete(IndexingJob).where(IndexingJob.article_id == second.id))
    world.db.commit()
    for collection, record_id in (("articles", second.id), ("cases", cases[0].id)):
        with world.deps.session() as db:
            requeue_record(db, collection, record_id, world.deps.storage_path)
            db.commit()
        assert process_next(world.deps.session, embeddings, client)
    world.db.expire_all()
    assert all(job.completed_at for job in world.db.scalars(select(IndexingJob)))
    assert [len(records) for records in points.values()] == [2, 2]

    if real_url:
        # These points must have been made visible by wait=true.
        with httpx.Client(base_url=real_url, timeout=5, trust_env=False) as qdrant_api:
            for collection, records in points.items():
                stored = (
                    qdrant_api.post(
                        f"/collections/{collection}/points",
                        json={"ids": list(records), "with_payload": True},
                    )
                    .raise_for_status()
                    .json()["result"]
                )
                assert {point["id"]: point["payload"] for point in stored} == {
                    point_id: point["payload"] for point_id, point in records.items()
                }
                point = next(iter(records.values()))
                matches = (
                    qdrant_api.post(
                        f"/collections/{collection}/points/query",
                        json={
                            "query": point["vector"],
                            "filter": {"must": [{"has_id": list(records)}]},
                            "limit": 1,
                        },
                    )
                    .raise_for_status()
                    .json()["result"]["points"]
                )
                assert matches[0]["id"] == point["id"]


@pytest.mark.parametrize("reverse", [False, True])
def test_article_dedup_semantic_only_after_run(world: World, reverse: bool) -> None:
    real_url = os.getenv("TEST_QDRANT_URL")
    if not real_url:
        pytest.skip("Set TEST_QDRANT_URL for PostgreSQL and Qdrant article deduplication")
    left = world.scraper.add("same-run", "invented-first", "Fictozen A.", abstract="Summary")
    right = world.scraper.add("same-run", "invented-second", "Fictozen B.")
    run = world.search()
    first, second = world.article(left), world.article(right)
    assert run.finished_at is not None
    assert (first.status, second.status) == ("selected", "selected")
    assert world.db.scalars(select(DuplicateCandidate)).all() == []
    jobs = list(world.db.scalars(select(ArticleDedupJob)))
    assert {job.outcome for job in jobs} == {"embeddings_disabled"}
    assert all(job.search_run_id == run.id and job.attempts == 0 for job in jobs)

    client = QdrantClient(real_url, 8)
    policy = Policy(
        version="synthetic",
        thresholds=Thresholds(title_abstract_both=0.1, mixed=0.1, title_both=0.1),
    )
    inactive = Policy(
        version="inactive",
        thresholds=Thresholds(title_abstract_both=None, mixed=None, title_both=None),
    )
    assert not process_comparison(world.deps.session, client, inactive)
    assert not process_comparison(world.deps.session, client, policy)
    if reverse:
        world.db.execute(
            update(IndexingJob)
            .where(IndexingJob.article_id == first.id)
            .values(available_at=datetime.now(UTC) + timedelta(days=1))
        )
        world.db.commit()
    assert process_next(world.deps.session, FakeEmbeddings(), client, "test-space")
    assert process_comparison(world.deps.session, client, policy)
    world.db.expire_all()
    early_id = second.id if reverse else first.id
    assert world.db.get_one(ArticleDedupJob, early_id).outcome == "partial_coverage"
    world.db.execute(update(IndexingJob).values(available_at=datetime.now(UTC)))
    world.db.commit()
    assert process_next(world.deps.session, FakeEmbeddings(), client, "test-space")
    assert process_comparison(world.deps.session, client, policy)

    candidate = world.db.scalars(select(DuplicateCandidate)).one()
    assert (candidate.article_low_id, candidate.article_high_id) == tuple(
        sorted((first.id, second.id))
    )
    assert candidate.search_run_id == run.id
    [evidence] = candidate.evidence.values()
    assert evidence["composition"] == "mixed"
    assert evidence["score"] >= evidence["threshold"] == 0.1
    assert evidence["exact_checks"] == {
        "doi": "unavailable",
        "sha256": "different",
        "title": "different",
    }
    requeue_comparison(world.db, early_id)
    world.db.commit()
    assert process_comparison(world.deps.session, client, policy)
    assert len(world.events(run, "article.duplicate_detected")) == 1
    assert len(world.db.scalars(select(DuplicateCandidate)).all()) == 1


def test_article_dedup_exact_intra_run_and_historical(world: World) -> None:
    left = world.scraper.add("same", "Fictozen-first", "Fictozen same.", doi="10.1234/AB")
    right = world.scraper.add(
        "same", "fictozen-first", "Fictozen same.", doi="https://doi.org/10.1234/ab"
    )
    first_run = world.search()
    first, second = world.article(left), world.article(right)
    assert first.status == second.status == "selected"
    pair = world.db.scalars(select(DuplicateCandidate)).one()
    assert (pair.article_low_id, pair.article_high_id) == tuple(sorted((first.id, second.id)))
    assert {value["criterion"] for value in pair.evidence.values()} == {"doi", "sha256", "title"}
    events = world.events(first_run, "article.duplicate_detected")
    assert [event.new_value["change"] for event in events] == ["new_pair", "new_evidence"]

    historical = Source(name="Different historic source", active=False)
    world.db.add(historical)
    world.db.flush()
    older = Article(
        source_id=historical.id,
        title="Historically published",
        doi="10.1234/ab",
        discovered_at=datetime.now(UTC),
        status="discarded",
        search_run_id=first_run.id,
    )
    world.db.add(older)
    world.db.commit()
    new = world.scraper.add("next", "third", "Fictozen new bytes.", doi="10.1234/AB")
    second_run = world.search()
    current = world.article(new)
    pairs = world.db.scalars(
        select(DuplicateCandidate).where(DuplicateCandidate.search_run_id == second_run.id)
    ).all()
    assert {pair.article_low_id for pair in pairs} == {first.id, second.id, older.id}
    assert all(pair.article_high_id == current.id for pair in pairs)
    assert len(world.events(second_run, "article.duplicate_detected")) == 3


def test_article_dedup_recovers_after_qdrant_failure(world: World) -> None:
    real_url = os.getenv("TEST_QDRANT_URL")
    if not real_url:
        pytest.skip("Set TEST_QDRANT_URL for PostgreSQL and Qdrant article deduplication")
    left = world.scraper.add("same-run", "with-summary", "Fictozen A.", doi="10.1234/abc")
    world.scraper.add("same-run", "other-summary", "Fictozen B.", doi="10.1234/ABC")
    run = world.search()
    first = world.article(left)
    policy = Policy(
        version="recovery-fixture",
        thresholds=Thresholds(title_abstract_both=0, mixed=0, title_both=0),
    )
    client = QdrantClient(real_url, 8)
    for _ in range(2):
        assert process_next(world.deps.session, FakeEmbeddings(), client, "test-space")

    def unavailable(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("synthetic outage")

    broken = QdrantClient(real_url, 8, transport=httpx.MockTransport(unavailable))
    second_job = world.db.scalars(
        select(ArticleDedupJob).where(ArticleDedupJob.article_id != first.id)
    ).one()
    second_id = second_job.article_id
    second_job.available_at = datetime.now(UTC) - timedelta(minutes=5)
    world.db.commit()
    assert process_comparison(world.deps.session, broken, policy)
    world.db.expire_all()
    second_job = world.db.get_one(ArticleDedupJob, second_id)
    assert second_job.outcome == "qdrant_unavailable"
    assert second_job.attempts == 1 and second_job.completed_at is None
    second_job.available_at = datetime.now(UTC) - timedelta(seconds=1)
    first_job = world.db.get_one(ArticleDedupJob, first.id)
    first_job.available_at = datetime.now(UTC) + timedelta(days=1)
    world.db.commit()
    assert process_comparison(world.deps.session, client, policy)
    world.db.expire_all()
    assert world.db.get_one(ArticleDedupJob, second_id).outcome == "completed_with_matches"
    for _ in range(3):
        world.db.execute(
            update(ArticleDedupJob).values(available_at=datetime.now(UTC) + timedelta(days=1))
        )
        job = world.db.get_one(ArticleDedupJob, first.id)
        job.available_at = datetime.now(UTC) - timedelta(seconds=1)
        world.db.commit()
        assert process_comparison(world.deps.session, broken, policy)
    world.db.expire_all()
    jobs = list(world.db.scalars(select(ArticleDedupJob).order_by(ArticleDedupJob.article_id)))
    assert jobs[0].attempts == 3 and jobs[0].outcome == "attempts_exhausted"
    requeue_comparison(world.db, first.id)
    world.db.commit()
    assert process_comparison(world.deps.session, client, policy)
    assert not process_comparison(world.deps.session, client, policy)
    world.db.expire_all()
    pair = world.db.scalars(select(DuplicateCandidate)).one()
    assert len(pair.evidence) == 2
    assert {
        event.new_value["change"] for event in world.events(run, "article.duplicate_detected")
    } == {"new_pair", "new_evidence"}
    assert world.db.get_one(ArticleDedupJob, first.id).outcome == "completed_with_matches"


@pytest.mark.parametrize("criterion", ["doi", "sha256", "title"])
def test_article_dedup_each_exact_criterion_alone(world: World, criterion: str) -> None:
    base = world.scraper.add("same", "Fictozen-left", "Fictozen original.", doi="10.1234/abc")
    name = "fictozen-left" if criterion == "title" else "Fictozen-right"
    text = "Fictozen original." if criterion == "sha256" else "Fictozen other."
    other = world.scraper.add(
        "same", name, text, doi="10.1234/ABC" if criterion == "doi" else "10.1234/xyz"
    )
    world.search()
    assert world.article(base).status == world.article(other).status == "selected"
    pair = world.db.scalars(select(DuplicateCandidate)).one()
    [evidence] = pair.evidence.values()
    assert evidence["criterion"] == criterion


def test_article_dedup_semantic_inter_run_with_unverified_history(world: World) -> None:
    real_url = os.getenv("TEST_QDRANT_URL")
    if not real_url:
        pytest.skip("Set TEST_QDRANT_URL for PostgreSQL and Qdrant article deduplication")
    older = world.scraper.add("first", "synthetic-historical", "Fictozen A.")
    legacy = world.scraper.add("first", "synthetic-legacy", "Fictozen legacy.")
    first_run = world.search()
    client = QdrantClient(real_url, 8)
    policy = Policy(
        version="inter-run-fixture",
        thresholds=Thresholds(title_abstract_both=0, mixed=0, title_both=0),
    )
    for _ in range(2):
        assert process_next(world.deps.session, FakeEmbeddings(), client, "test-space")
    historical = world.article(older)
    legacy_article = world.article(legacy)
    world.db.execute(
        update(IndexingJob)
        .where(IndexingJob.article_id == legacy_article.id)
        .values(vector_profile=None)
    )
    world.db.commit()
    assert process_comparison(world.deps.session, client, policy)
    assert process_comparison(world.deps.session, client, policy)
    newer = world.scraper.add("later", "synthetic-later", "Fictozen B.")
    second_run = world.search()
    recent = world.article(newer)
    assert first_run.id != second_run.id
    assert process_next(world.deps.session, FakeEmbeddings(), client, "test-space")
    assert process_comparison(world.deps.session, client, policy)
    world.db.expire_all()
    pair = world.db.scalars(select(DuplicateCandidate)).one()
    assert (pair.article_low_id, pair.article_high_id) == (historical.id, recent.id)
    assert pair.search_run_id == second_run.id
    assert world.db.get_one(ArticleDedupJob, recent.id).outcome == "partial_coverage"
    assert (
        world.db.get_one(ArticleDedupJob, legacy_article.id).outcome == "vector_profile_unverified"
    )


def test_article_dedup_exact_works_when_semantic_policy_is_unavailable(world: World) -> None:
    world.deps = replace(world.deps, indexing_enabled=True)
    world.monkeypatch.setattr(worker, "_deps", lambda: world.deps)
    world.monkeypatch.setattr(article_dedup, "load_policy", lambda: None)
    world.scraper.add("same", "Fictozen-left", "Fictozen A.", doi="10.1234/abc")
    other = world.scraper.add("same", "Fictozen-right", "Fictozen B.", doi="10.1234/abc")
    run = world.search()
    article = world.article(other)
    assert article.status == "selected"
    assert world.db.get_one(ArticleDedupJob, article.id).outcome == "policy_not_configured"
    assert len(world.events(run, "article.duplicate_detected")) == 1


def test_article_policy_activation_recovers_deferred_modes_without_reindexing(world: World) -> None:
    real_url = os.getenv("TEST_QDRANT_URL")
    if not real_url:
        pytest.skip("Set TEST_QDRANT_URL for PostgreSQL and Qdrant article deduplication")
    world.deps = replace(world.deps, indexing_enabled=True)
    world.monkeypatch.setattr(worker, "_deps", lambda: world.deps)
    world.scraper.add("same", "brief-one", "Fictozen A.")
    world.scraper.add("same", "brief-two", "Fictozen B.")
    world.scraper.add("same", "study-three", "Fictozen C.", abstract="Synthetic abstract")
    world.search()
    client = QdrantClient(real_url, 8)
    for _ in range(3):
        assert process_next(world.deps.session, FakeEmbeddings(), client, "test-space")

    assert not process_comparison(world.deps.session, client, article_dedup.load_policy())
    world.db.expire_all()
    jobs = list(world.db.scalars(select(ArticleDedupJob)))
    assert all(job.outcome == "policy_inactive" and job.attempts == 0 for job in jobs)
    original_profiles = {
        job.article_id: job.vector_profile for job in world.db.scalars(select(IndexingJob))
    }

    partial = Policy(
        version="one-mode",
        thresholds=Thresholds(title_abstract_both=None, mixed=None, title_both=0),
    )
    for _ in range(3):
        assert process_comparison(world.deps.session, client, partial)
    assert not process_comparison(world.deps.session, client, partial)
    world.db.expire_all()
    assert all(job.outcome == "partial_coverage" and job.deferred_modes for job in jobs)
    pair = world.db.scalars(select(DuplicateCandidate)).one()
    [first] = pair.evidence.values()
    assert first["composition"] == "title_both"

    expanded = Policy(
        version="two-modes", thresholds=Thresholds(title_abstract_both=None, mixed=0, title_both=0)
    )
    for _ in range(3):
        assert process_comparison(world.deps.session, client, expanded)
    assert not process_comparison(world.deps.session, client, expanded)
    world.db.expire_all()
    assert all(job.outcome == "completed_with_matches" and not job.deferred_modes for job in jobs)
    candidates = world.db.scalars(select(DuplicateCandidate)).all()
    assert len(candidates) == 3
    assert {e["composition"] for pair in candidates for e in pair.evidence.values()} == {
        "title_both",
        "mixed",
    }
    assert {
        job.article_id: job.vector_profile for job in world.db.scalars(select(IndexingJob))
    } == (original_profiles)

    fully_checked = expanded.model_copy(update={"version": "future-policy"})
    assert not process_comparison(world.deps.session, client, fully_checked)


def test_article_qdrant_target_revision_mismatch_retries(world: World) -> None:
    real_url = os.getenv("TEST_QDRANT_URL")
    if not real_url:
        pytest.skip("Set TEST_QDRANT_URL for PostgreSQL and Qdrant article deduplication")
    left = world.scraper.add("same", "brief-one", "Fictozen A.")
    world.scraper.add("same", "brief-two", "Fictozen B.")
    run = world.search()
    source_id = world.article(left).id
    client = QdrantClient(real_url, 8)
    for _ in range(2):
        assert process_next(world.deps.session, FakeEmbeddings(), client, "test-space")
    world.db.execute(
        update(ArticleDedupJob)
        .where(ArticleDedupJob.article_id != source_id)
        .values(available_at=datetime.now(UTC) + timedelta(days=1))
    )
    world.db.commit()

    def mismatch(request: httpx.Request) -> httpx.Response:
        with httpx.Client(timeout=5, trust_env=False) as http:
            response = http.send(request)
        if request.url.path.endswith("/query"):
            data = response.json()
            data["result"]["points"][0]["payload"]["vector_revision"] = "different-revision"
            return httpx.Response(200, json=data)
        return response

    policy = Policy(
        version="revision-race", thresholds=Thresholds(title_abstract_both=0, mixed=0, title_both=0)
    )
    assert process_comparison(
        world.deps.session,
        QdrantClient(real_url, 8, transport=httpx.MockTransport(mismatch)),
        policy,
    )
    world.db.expire_all()
    job = world.db.get_one(ArticleDedupJob, source_id)
    assert job.outcome == "partial_coverage" and job.completed_at is None
    assert not world.events(run, "article.duplicate_detected")
    job.available_at = datetime.now(UTC) - timedelta(seconds=1)
    world.db.commit()
    assert process_comparison(world.deps.session, client, policy)
    world.db.expire_all()
    assert job.outcome == "completed_with_matches" and job.attempts == 2
    assert len(world.events(run, "article.duplicate_detected")) == 1


@pytest.mark.parametrize(
    ("route", "status", "attempts", "outcome"),
    [
        ("query", 503, 3, "attempts_exhausted"),
        ("query", 400, 1, "permanent_error"),
        ("source", 503, 3, "attempts_exhausted"),
    ],
)
def test_article_policy_recovers_deferred_mode_after_qdrant_failure(
    world: World, route: str, status: int, attempts: int, outcome: str
) -> None:
    from agent import article_similarity

    real_url = os.getenv("TEST_QDRANT_URL")
    if not real_url:
        pytest.skip("Set TEST_QDRANT_URL for PostgreSQL and Qdrant article deduplication")
    world.monkeypatch.setattr(article_similarity, "BATCH_SIZE", 1)
    source = world.scraper.add("same", "a-source", "Fictozen A.")
    active = world.scraper.add("same", "b-active", "Fictozen B.")
    deferred = world.scraper.add("same", "c-deferred", "Fictozen C.", abstract="Synthetic abstract")
    world.search()
    source_id = world.article(source).id
    active_id = world.article(active).id
    deferred_id = world.article(deferred).id
    assert active_id < deferred_id
    client = QdrantClient(real_url, 8)
    for _ in range(3):
        assert process_next(world.deps.session, FakeEmbeddings(), client, "test-space")
    world.db.execute(
        update(ArticleDedupJob)
        .where(ArticleDedupJob.article_id != source_id)
        .values(available_at=datetime.now(UTC) + timedelta(days=1))
    )
    world.db.commit()

    requests = []

    def fail(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/query"):
            requests.append(json.loads(request.content)["filter"]["must"][0]["has_id"])
            return httpx.Response(status)
        if route == "source" and request.url.path.endswith(f"/points/{source_id}"):
            return httpx.Response(status)
        with httpx.Client(timeout=5, trust_env=False) as http:
            return http.send(request)

    failing = QdrantClient(real_url, 8, transport=httpx.MockTransport(fail))
    partial = Policy(
        version="one-mode",
        thresholds=Thresholds(title_abstract_both=None, mixed=None, title_both=0),
    )
    for _ in range(attempts):
        assert process_comparison(world.deps.session, failing, partial)
        world.db.expire_all()
        job = world.db.get_one(ArticleDedupJob, source_id)
        assert job.deferred_modes
        if job.completed_at is None:
            job.available_at = datetime.now(UTC) - timedelta(seconds=1)
            world.db.commit()
    assert job.outcome == outcome and job.attempts == attempts
    assert requests == ([[active_id]] * attempts if route == "query" else [])
    assert not process_comparison(world.deps.session, failing, partial)

    expanded = Policy(
        version="two-modes", thresholds=Thresholds(title_abstract_both=None, mixed=0, title_both=0)
    )
    assert process_comparison(world.deps.session, client, expanded)
    world.db.expire_all()
    assert job.outcome == "completed_with_matches" and job.attempts == 1
    assert not job.deferred_modes
    assert {pair.article_high_id for pair in world.db.scalars(select(DuplicateCandidate))} == {
        active_id,
        deferred_id,
    }


def test_duplicate_pause_releases_worker_and_waits_for_both_pairs(world: World) -> None:
    from app.duplicate_decisions import DecisionRequest, decide
    from app.duplicate_detail import view
    from app.models import DuplicatePause

    one = world.scraper.add("issue", "one", "examplamine first", doi="10.1234/duplicate")
    two = world.scraper.add("issue", "two", "examplamine second", doi="10.1234/duplicate")
    three = world.scraper.add("issue", "three", "examplamine third", doi="10.1234/duplicate")
    independent = world.scraper.add("issue", "independent", "examplamine independent")
    run = world.search()
    target = world.article(three)
    assert world.article(independent).status == "selected"
    assert run.finished_at is not None
    pause = world.db.scalar(graph.active_pause(target.id))
    assert pause is not None
    assert pause.state == "waiting"
    later = world.search()
    assert later.finished_at is not None

    pairs = list(
        world.db.scalars(
            select(DuplicateCandidate)
            .where(DuplicateCandidate.article_high_id == target.id)
            .order_by(DuplicateCandidate.id)
        )
    )
    assert len(pairs) == 2
    for candidate in pairs:
        detail = view(world.db, "article", candidate)
        decide(
            world.db,
            "article",
            candidate.id,
            "user",
            uuid4().hex,
            DecisionRequest(
                outcome="dismissed",
                justification="Synthetic document match",
                review_version=detail.review_version,
            ),
        )
        world.db.commit()
        for _ in range(6):
            graph.resume_duplicate_review(world.deps)
        world.db.expire_all()
        saved = world.db.get_one(DuplicatePause, pause.id)
        assert saved.state == ("resumed" if candidate.id == pairs[-1].id else "waiting")
    assert world.article(one).status == world.article(two).status == "selected"


def test_second_checkpoint_session_cannot_enter_the_same_article(world: World) -> None:
    url = world.scraper.add("issue", "executor", "examplamine")
    run = world.search()
    article = world.article(url)
    with graph.checkpointer() as first, graph.checkpointer() as second:
        with graph.graph_execution(first, article.id, run.id) as acquired:
            assert acquired
            with graph.graph_execution(second, article.id, run.id) as competing:
                assert not competing
        with graph.graph_execution(second, article.id, run.id) as reclaimed:
            assert reclaimed


def test_pause_recovers_between_obligations_and_interrupt(world: World) -> None:
    from app.models import DuplicatePause

    doi = f"10.1234/{uuid4().hex}"
    world.scraper.add("issue", "reference", "examplamine reference", doi=doi)
    world.scraper.add("issue", "interrupted", "examplamine interrupted", doi=doi)
    prepare = graph.prepare_pause

    def stop_after_commit(*args):
        pause_id = prepare(*args)
        if pause_id:
            raise RuntimeError("synthetic crash before checkpoint")
        return pause_id

    with world.monkeypatch.context() as patch:
        patch.setattr(graph, "prepare_pause", stop_after_commit)
        with pytest.raises(RuntimeError, match="synthetic crash"):
            world.search()
    pause = world.db.scalars(
        select(DuplicatePause)
        .join(
            Article,
            Article.id == DuplicatePause.article_id,
        )
        .where(Article.source_id == world.source.id, DuplicatePause.state == "preparing")
    ).one()
    article_id = pause.article_id
    assert pause.state == "preparing"
    graph.resume_duplicate_review(world.deps)
    world.db.expire_all()
    recovered = world.db.get_one(DuplicatePause, pause.id)
    assert recovered.state == "waiting"
    assert recovered.interrupt_id
    assert recovered.checkpoint_id
    with graph.checkpointer() as saver:
        compiled = graph.build_graph(world.deps).compile(checkpointer=saver)
        snapshot = compiled.get_state({"configurable": {"thread_id": str(article_id)}})
        assert snapshot.interrupts[0].value == {"pause_id": pause.id}

    from app.requeue_duplicate_pause import requeue_failed_pause

    recovered.state = "failed"
    recovered.diagnostic = "incompatible_checkpoint"
    recovered.checkpoint_id = "different-checkpoint"
    recovered.available_at = None
    world.db.commit()
    with pytest.raises(ValueError, match="Incompatible checkpoint"):
        requeue_failed_pause(world.deps, pause.id)
    world.db.refresh(recovered)
    assert recovered.state == "failed"
    assert recovered.checkpoint_id == "different-checkpoint"
    assert recovered.available_at is None


def test_resume_reconciles_checkpoint_after_finalization_failure(world: World) -> None:
    from app.duplicate_decisions import DecisionRequest, decide
    from app.duplicate_detail import view
    from app.models import DuplicatePause

    world.scraper.add("issue", "reference", "examplamine reference", doi="10.1234/duplicate")
    target = world.scraper.add("issue", "resume", "examplamine resume", doi="10.1234/duplicate")
    world.search()
    article = world.article(target)
    pause = world.db.scalar(graph.active_pause(article.id))
    assert pause is not None
    candidate = world.db.scalars(
        select(DuplicateCandidate).where(DuplicateCandidate.article_high_id == article.id)
    ).one()
    detail = view(world.db, "article", candidate)
    decide(
        world.db,
        "article",
        candidate.id,
        "user",
        uuid4().hex,
        DecisionRequest(
            outcome="dismissed",
            justification="Synthetic recovery",
            review_version=detail.review_version,
        ),
    )
    world.db.commit()

    from agent import duplicate_pause

    checkpoint = duplicate_pause.update_checkpoint

    def fail_finalization(session, pause_id, lease, snapshot):
        if snapshot.values.get("resumed_duplicate_pause_id") == pause_id:
            raise RuntimeError("synthetic crash after checkpoint")
        return checkpoint(session, pause_id, lease, snapshot)

    with world.monkeypatch.context() as patch:
        patch.setattr(duplicate_pause, "update_checkpoint", fail_finalization)
        # Both endpoints may have admitted the same pair at their cutoff.
        for _ in range(3):
            graph.resume_duplicate_review(world.deps)
    world.db.expire_all()
    saved = world.db.get_one(DuplicatePause, pause.id)
    assert saved.diagnostic == "RuntimeError", (saved.state, saved.attempts, saved.available_at)
    saved.attempts = duplicate_pause.MAX_ATTEMPTS
    saved.available_at = world.db.scalar(select(func.clock_timestamp()))
    world.db.commit()
    graph.resume_duplicate_review(world.deps)
    world.db.expire_all()
    saved = world.db.get_one(DuplicatePause, pause.id)
    assert saved.state == "failed"
    assert saved.diagnostic == "attempts_exhausted"

    from app.requeue_duplicate_pause import requeue_failed_pause

    cutoff = saved.created_at
    requeue_failed_pause(world.deps, pause.id)
    graph.resume_duplicate_review(world.deps)
    world.db.expire_all()
    assert world.db.get_one(DuplicatePause, pause.id).state == "resumed"
    assert world.db.get_one(DuplicatePause, pause.id).created_at == cutoff
    with pytest.raises(ValueError, match="failed, incomplete pause"):
        requeue_failed_pause(world.deps, pause.id)


def test_late_case_candidate_stays_outside_finished_cutoff(world: World) -> None:
    from datetime import date

    from app.duplicate_detail import view
    from app.duplicate_rules import clinical_blocked
    from app.models import CaseDuplicateCandidate, DuplicateObligation

    urls = [
        world.scraper.add("issue", "late-origin", "examplamine reference"),
        world.scraper.add("issue", "late-peer", "examplamine peer"),
    ]
    run = world.search()
    older, incoming = [
        Case(
            article_id=world.article(url).id,
            type="possible_adverse_case",
            status=status,
            day_zero=date.today(),
        )
        for url, status in zip(urls, ("approved", "in_progress"), strict=True)
    ]
    world.db.add_all([older, incoming])
    world.db.flush()
    low, high = sorted([older.id, incoming.id])
    candidate = CaseDuplicateCandidate(
        case_low_id=low,
        case_high_id=high,
        origin_case_id=older.id,
        search_run_id=run.id,
        created_at=world.db.scalar(select(func.clock_timestamp())),
    )
    world.db.add(candidate)
    world.db.commit()
    assert view(world.db, "case", candidate).late
    assert world.db.scalars(select(Case.id).where(clinical_blocked())).all() == [incoming.id]
    assert (
        world.db.scalar(
            select(DuplicateObligation).where(DuplicateObligation.case_candidate_id == candidate.id)
        )
        is None
    )
    with graph.checkpointer() as saver:
        compiled = graph.build_graph(world.deps).compile(checkpointer=saver)
        snapshot = compiled.get_state({"configurable": {"thread_id": str(incoming.article_id)}})
        assert not snapshot.interrupts


def test_checkpoint_recovers_crash_before_preparing_a_pause(world: World) -> None:
    doi = f"10.1234/{uuid4().hex}"
    world.scraper.add("issue", "first", "examplamine first", doi=doi)
    world.scraper.add("issue", "second", "examplamine second", doi=doi)
    interrupted = []

    def fail_before_prepare(session, article_id, run_id):
        interrupted.append(article_id)
        raise RuntimeError("synthetic crash before pause")

    with world.monkeypatch.context() as patch:
        patch.setattr(graph, "prepare_pause", fail_before_prepare)
        with pytest.raises(RuntimeError, match="synthetic crash before pause"):
            world.search()
    [article_id] = interrupted
    assert world.db.scalar(graph.active_pause(article_id)) is None
    for _ in range(5):
        graph.resume_duplicate_review(world.deps)
        if pause := world.db.scalar(graph.active_pause(article_id)):
            break
    assert pause is not None
    assert pause.state == "waiting"
    assert pause.interrupt_id


def test_committed_clear_cutoff_is_reused_after_candidate_arrives(world: World) -> None:
    from app.models import DuplicatePause

    first = world.scraper.add("issue", "clear-cutoff-a", "examplamine first")
    second = world.scraper.add("issue", "clear-cutoff-b", "examplamine second")
    run = world.search()
    target = world.article(first)
    peer = world.article(second)
    low, high = sorted([target.id, peer.id])
    cutoff = world.db.scalars(
        select(DuplicatePause).where(DuplicatePause.article_id == target.id)
    ).one()
    world.db.add(
        DuplicateCandidate(
            article_low_id=low,
            article_high_id=high,
            origin_article_id=target.id,
            search_run_id=run.id,
            evidence={},
        )
    )
    world.db.commit()

    assert graph.prepare_pause(world.deps.session, target.id, run.id) is None
    assert world.db.scalars(
        select(DuplicatePause.id).where(DuplicatePause.article_id == target.id)
    ).all() == [cutoff.id]


def test_stale_orphan_scan_cannot_replace_newer_registration(world: World) -> None:
    from app.models import ArticleGraphExecution

    url = world.scraper.add("issue", "orphan-owner", "examplamine")
    run = world.search()
    article = world.article(url)

    def abandon_session():
        with pytest.raises(RuntimeError, match="synthetic lost worker"):
            with (
                graph.checkpointer() as saver,
                graph.graph_execution(saver, article.id, run.id) as acquired,
            ):
                assert acquired
                raise RuntimeError("synthetic lost worker")
        world.db.expire_all()
        saved = world.db.get_one(ArticleGraphExecution, article.id)
        return saved.backend_pid, saved.backend_start

    old = abandon_session()
    new = abandon_session()
    assert new != old
    with graph.checkpointer() as saver:
        with graph.graph_execution(saver, article.id, run.id, orphan=old) as stale:
            assert not stale
        with graph.graph_execution(saver, article.id, run.id, orphan=new) as current:
            assert current
