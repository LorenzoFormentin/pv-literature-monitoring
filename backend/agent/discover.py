"""discover (plan 6, node 1): the articles of a source that are new and inside the search window.

It runs once per search, before the per-article graph: a thread is named after its article, so the
article has to exist first (deviation from plan 6, ADR 0013).
"""

import calendar
import time
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agent.deps import Deps
from app.audit import AgentDetails, Event, record_event
from app.config import Settings
from app.models import AppSetting, Article, Journal, SearchRun, Source
from app.scraper_client import ArticleMetadata, ScraperError, SourceRef

WINDOW_KEY = "search_window_months"
DEFAULT_WINDOW_MONTHS = 12
# shortcut: stop after two issues in a row with nothing inside the window (supplements and issues
# out of order); read further if a source mixes older issues with newer ones more than that.
ISSUES_OUTSIDE_BEFORE_STOPPING = 2


def window_start(db: Session, today: date) -> date:
    setting = db.get(AppSetting, WINDOW_KEY)
    months = setting.value if setting else DEFAULT_WINDOW_MONTHS
    if type(months) is not int or not 1 <= months <= 1200:
        raise ValueError(f"app_settings.{WINDOW_KEY} must be a positive integer, got {months!r}")
    year, month = divmod(today.year * 12 + today.month - 1 - months, 12)
    return date(year, month + 1, min(today.day, calendar.monthrange(year, month + 1)[1]))


def last_search_start(db: Session) -> date | None:
    """Day the latest succeeded search that consulted a source began: what is published after it
    is new (ADR 0029). A search with no active source looked at nothing and does not count.
    shortcut: a source that failed in that search is not looked at again for older items; upgrade by
    keeping a window per source if sources are often down."""
    started = db.scalar(
        select(func.max(SearchRun.started_at)).where(
            SearchRun.outcome == "succeeded", func.cardinality(SearchRun.source_ids) > 0
        )
    )
    return started.astimezone(UTC).date() if started else None


def in_window(published: date | None, year: int | None, start: date) -> bool:
    """Whether the article can be that recent. Only a year: its last day, for this comparison
    only, never stored. No date at all: included, a missed case costs more than noise."""
    if published is None and year is not None and 1 <= year <= 9999:
        published = date(year, 12, 31)
    return published is None or published >= start


def discover_source(
    deps: Deps, source: SourceRef, run_id: int, trigger: str, start: date
) -> dict[int, str]:
    """Register the new articles of one source. Returns {article id: PDF URL, "" if it has none}."""
    started = time.monotonic()
    new: dict[int, str] = {}
    pages: list[str] = []
    errors: list[str] = []
    counts = {"already_known": 0, "out_of_window": 0}
    limits = Settings()
    limit_reached = None
    failure = None
    try:
        top = deps.scraper.toc(source, source.url)
    except ScraperError as error:
        failure = str(error)
    else:
        pages.append(top.consulted_url)
        # The configured page may itself list articles (a current issue) besides other issues.
        groups: list[str | None] = ([None] if top.articles else []) + list(top.issues)
        outside = 0
        for position, issue in enumerate(groups):
            if position >= limits.search_max_issues_per_source:
                limit_reached = "list pages"
                break
            try:
                articles = top.articles
                if issue is not None:
                    toc = deps.scraper.toc(source, issue)
                    articles = toc.articles
                    pages.append(toc.consulted_url)
            except ScraperError as error:
                errors.append(f"{issue}: {error}")
                continue
            inside = unknown = False
            for url in articles:
                if len(new) >= limits.search_max_articles_per_source:
                    limit_reached = "new articles"
                    break
                with deps.session() as db:
                    known = db.execute(
                        select(Article.publication_date, Article.publication_year).where(
                            Article.source_id == source.id, Article.url == url
                        )
                    ).first()
                if known:
                    counts["already_known"] += 1
                    inside |= in_window(known[0], known[1], start)
                    continue
                try:
                    metadata = deps.scraper.article(source, url)
                except ScraperError as error:
                    errors.append(f"{url}: {error}")
                    unknown = True
                    continue
                if not in_window(metadata.publication_date, metadata.publication_year, start):
                    counts["out_of_window"] += 1
                    continue
                inside = True
                new[_register(deps, source, run_id, url, metadata)] = metadata.pdf_url or ""
            # An issue that could not be read says nothing about its age.
            outside = 0 if inside else outside + (not unknown)
            if limit_reached or outside >= ISSUES_OUTSIDE_BEFORE_STOPPING:
                break

    result = "failed" if failure else "ok"
    with deps.session() as db:
        row = db.get_one(Source, source.id)
        row.last_checked_at = datetime.now(UTC)
        row.last_check_result = (
            f"failed: {failure}" if failure else f"ok, {len(errors)} errors" if errors else "ok"
        )
        record_event(
            db,
            Event(
                actor_type="agent",
                action="source.consulted",
                entity_id=str(source.id),
                search_run_id=run_id,
                new_value={
                    "url": source.url,
                    "outcome": result,
                    "pages": pages,
                    "registered": len(new),
                    **counts,
                    "limit_reached": limit_reached,
                    "errors": errors[:5],
                    "error_count": len(errors),
                    "window_start": start.isoformat(),
                },
                reason=failure or f"Active source, {trigger} search",
                agent_details=AgentDetails(
                    duration_ms=int((time.monotonic() - started) * 1000), outcome=result
                ),
            ),
        )
        db.commit()
    return new


def _register(
    deps: Deps, source: SourceRef, run_id: int, url: str, metadata: ArticleMetadata
) -> int:
    """The article row (day zero is now) and its article.discovered event, in one transaction."""
    with deps.session() as db:
        article = Article(
            source_id=source.id,
            search_run_id=run_id,
            journal_id=_journal(db, metadata.journal),
            title=metadata.title,
            abstract=metadata.abstract,
            authors=metadata.authors or None,
            publication_year=metadata.publication_year,
            publication_date=metadata.publication_date,
            volume=metadata.volume,
            pages=metadata.pages,
            doi=metadata.doi,
            url=url,
            discovered_at=datetime.now(UTC),
            status="discovered",
        )
        db.add(article)
        db.flush()
        record_event(
            db,
            Event(
                actor_type="agent",
                action="article.discovered",
                entity_id=url,
                search_run_id=run_id,
                new_value={
                    "article_id": article.id,
                    "source_id": source.id,
                    "title": article.title,
                },
                agent_details=AgentDetails(outcome="succeeded"),
            ),
        )
        db.commit()
        return article.id


def _journal(db: Session, name: str | None) -> int | None:
    """Find or create, ignoring case and extra spaces (ADR 0004)."""
    name = " ".join((name or "").split())
    if not name:
        return None
    normalized = func.lower(func.btrim(func.regexp_replace(Journal.name, r"\s+", " ", "g")))
    query = select(Journal.id).where(normalized == func.lower(name))
    if found := db.scalar(query):
        return found
    journal = Journal(name=name)
    try:
        with db.begin_nested():
            db.add(journal)
    except IntegrityError:
        return db.scalar(query)
    return journal.id
