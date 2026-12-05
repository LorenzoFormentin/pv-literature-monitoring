"""A whole search on PostgreSQL: fake scraper and OCR, real checkpointer, the queue run by hand.

Rows are rolled back; checkpoints are written on their own connection and deleted at the end.
All journals, articles and products are invented.
"""

import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import Engine, delete, select, update
from sqlalchemy.orm import Session

from agent import graph
from agent.deps import Deps
from app import search_runs, worker
from app.models import Article, AuditEvent, Journal, Product, SearchRun, Source
from app.ocr import Block, ExtractedText, OcrError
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
    def __init__(self, db: Session, deps: Deps, queue: list[tuple]) -> None:
        self.db, self.deps, self.queue = db, deps, queue
        self.scraper: FakeScraper = deps.scraper
        self.ocr: FakeOcr = deps.ocr
        self.source = Source(name=f"test {uuid4()}", url=ARCHIVE, adapter="ojs", active=True)
        db.add(self.source)
        db.add(Product(active_ingredient="examplamine", brand_names=["Fictozen"], synonyms=[]))
        db.commit()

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
        deps = Deps(session, FakeScraper(tmp_path), FakeOcr(), tmp_path)
        monkeypatch.setattr(worker, "_deps", lambda: deps)
        monkeypatch.setattr(worker, "get_session", session)
        for task in (worker.process, worker.finish):
            monkeypatch.setattr(task, "delay", lambda *args, task=task: queue.append((task, args)))
        with session() as db:
            db.execute(update(SearchRun).values(finished_at=datetime.now(UTC)))
            db.execute(update(Source).values(active=False))
            db.execute(delete(Product))
            db.commit()
            world = World(db, deps, queue)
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
        "sources": 1,
        "sources_failed": 0,
        "new_articles": 3,
        "selected": 2,
        "discarded": 1,
        "not_judged": 0,
    }
    article = world.article(named)
    assert article.status == "selected"
    assert article.storage_path == f"raw/source-{world.source.id}/{THIS_YEAR}/{article.id}.pdf"
    assert article.publication_date is None  # 31 December is used to compare, never stored
    assert world.actions(article) == [
        "article.fetched",
        "article.text_extracted",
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

    world.scraper.broken.clear()
    again = world.search()  # the metadata is read again to learn where the PDF is
    assert (again.counts["selected"], again.counts["not_judged"]) == (1, 0)
    assert world.article(url).status == "selected"


def test_a_failed_extraction_does_not_download_again(world: World) -> None:
    url = world.scraper.add("new", "scan", "examplamine")
    world.ocr.error = "OCR service unreachable"

    run = world.search()

    assert world.article(url).status == "text_extraction_failed"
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
