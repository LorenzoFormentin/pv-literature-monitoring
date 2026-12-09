"""A search run around the per-article graph: discover first, close when every article is done."""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agent import case_extraction, screening
from agent.deps import Deps
from agent.discover import discover_source, last_search_start, window_start
from agent.graph import AWAITING_EXTRACTION, AWAITING_SCREENING, FINAL_STATUSES, monitored_products
from app.models import Article, AuditEvent, DuplicatePause, SearchRun, Source
from app.scraper_client import SourceRef
from app.search_runs import close_run, open_run


def active_sources(db: Session) -> list[SourceRef]:
    rows = db.scalars(
        select(Source)
        .where(Source.active, Source.url.is_not(None), Source.adapter.is_not(None))
        .order_by(Source.id)
    )
    return [SourceRef(id=row.id, url=row.url, adapter=row.adapter) for row in rows]


def start_search(deps: Deps, run_id: int) -> list[tuple[int, str | None]] | None:
    """Discover, then return the articles to process as (id, PDF URL or None if not known): the new
    ones and those an earlier search left unfinished. None: there is nothing to continue."""
    with deps.session() as db:
        run = db.get(SearchRun, run_id)
        if run is None or run.finished_at is not None:
            return None  # already closed, e.g. expired before the job was picked up
    has_products = bool(monitored_products(deps))
    with deps.session() as db:
        if not (run := open_run(db, run_id)):
            return None
        if not has_products:
            # Without products every article would be discarded: no source is contacted.
            close_run(
                db,
                run,
                "failed",
                reason="No monitored products are configured",
                notification_reason="no_products",
            )
            db.commit()
            return None
        if deps.screening_enabled:
            try:
                screening.check_ready(db)
                if deps.extraction_active:
                    case_extraction.check_ready(db)
            except Exception as error:  # files, settings and definitions that could not be read
                reason = f"The screening cannot start: {type(error).__name__}: {str(error)[:200]}"
                close_run(db, run, "failed", reason=reason, notification_reason="configuration")
                db.commit()
                return None
        sources = active_sources(db)
        run.source_ids = [source.id for source in sources]
        trigger = run.trigger
        start = last_search_start(db) or window_start(db, datetime.now(UTC).date())
        db.commit()  # the run stays open, but nothing stays locked while the search works

    new: dict[int, str] = {}
    for source in sources:
        new |= discover_source(deps, source, run_id, trigger, start)

    # Articles waiting for a stage that is not enabled have nothing to do yet.
    done = FINAL_STATUSES
    if not deps.screening_enabled:
        done += AWAITING_SCREENING
    if not deps.extraction_active:
        done += AWAITING_EXTRACTION
    with deps.session() as db:
        pending = db.scalars(
            select(Article.id)
            .where(Article.source_id.in_([source.id for source in sources]))
            .where(Article.status.not_in(done))
            .where(
                ~select(DuplicatePause.id)
                .where(
                    DuplicatePause.article_id == Article.id, DuplicatePause.completed_at.is_(None)
                )
                .exists()
            )
            .order_by(Article.id)
        ).all()
    return [(article_id, new.get(article_id)) for article_id in pending]


def finish_search(deps: Deps, run_id: int) -> None:
    """Close the run with its counts. Queued after the last article of the run."""
    with deps.session() as db:
        if not (run := open_run(db, run_id)):
            return
        events = (
            select(func.count()).select_from(AuditEvent).where(AuditEvent.search_run_id == run_id)
        )

        def count(action: str, *conditions) -> int:
            return db.scalar(events.where(AuditEvent.action == action, *conditions))

        def in_state(*statuses: str) -> int:
            return db.scalar(
                select(func.count())
                .select_from(Article)
                .where(Article.source_id.in_(run.source_ids), Article.status.in_(statuses))
            )

        screened = AuditEvent.new_value["decision"].astext
        counts = {
            "awaiting_duplicate_review": db.scalar(
                select(func.count())
                .select_from(DuplicatePause)
                .where(
                    DuplicatePause.search_run_id == run_id,
                    DuplicatePause.completed_at.is_(None),
                    DuplicatePause.kind == "duplicate",
                )
            ),
            "awaiting_clinical_review": db.scalar(
                select(func.count())
                .select_from(DuplicatePause)
                .where(
                    DuplicatePause.search_run_id == run_id,
                    DuplicatePause.completed_at.is_(None),
                    DuplicatePause.kind == "clinical",
                )
            ),
            "sources": len(run.source_ids),
            "sources_failed": count(
                "source.consulted", AuditEvent.new_value["outcome"].astext == "failed"
            ),
            "new_articles": count("article.discovered"),
            "selected": count("article.selected"),
            "discarded": count("article.discarded"),
            "screening_enabled": int(deps.screening_enabled),
            "screened_in": count("article.screened", screened == "relevant"),
            "screened_out": count("article.screened", screened != "relevant"),
            "screening_failed": count("article.screening_failed"),
            "extraction_enabled": int(deps.extraction_active),
            "cases_created": count("case.created"),
            "no_case_found": count(
                "article.extracted", AuditEvent.new_value["cases"].astext == "0"
            ),
            "extraction_failed": count("article.extraction_failed"),
            # Screened in and not extracted yet: the search is not complete for them (ADR 0015).
            "awaiting_extraction": in_state("screened_in"),
            # Selected and not screened yet (all of them while the screening is not enabled): the
            # search is not complete for them (ADR 0014).
            "awaiting_screening": in_state("selected"),
            # Failed or never reached: they hold no judgement and the next search takes them again.
            "not_judged": db.scalar(
                select(func.count())
                .select_from(Article)
                .where(Article.source_id.in_(run.source_ids))
                .where(Article.status.not_in((*FINAL_STATUSES, "selected", "screened_in")))
            ),
        }
        if counts["sources"] and counts["sources_failed"] == counts["sources"]:
            close_run(
                db,
                run,
                "failed",
                counts,
                reason="No source could be consulted",
                notification_reason="source_access",
            )
        else:
            close_run(db, run, "succeeded", counts)
        db.commit()
