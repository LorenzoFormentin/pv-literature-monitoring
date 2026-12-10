"""The per-article graph from fetch through case extraction (plan section 6).

One PostgreSQL-checkpointed thread per article. State holds only IDs and flags.
"""

import hashlib
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import NotRequired, TypedDict

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from psycopg.rows import dict_row
from sqlalchemy import func, select

from agent.article_dedup import check_article
from agent.case_extraction import extract_cases
from agent.deps import Deps
from agent.duplicate_pause import (
    active_pause,
    claim_pause,
    defer_pause,
    prepare_clinical_pause,
    prepare_pause,
    reconcile,
    update_checkpoint,
)
from agent.graph_execution import ORPHAN, graph_execution
from agent.prefilter import ProductTerms, find_products, products_hash
from agent.screening import screen_article
from app.audit import AgentDetails, Event, record_event
from app.config import Settings
from app.extraction import ExtractedArticle, extract_article
from app.models import Article, AuditEvent, Product, SearchRun, Source
from app.scraper_client import ScraperError, SourceRef

# Nothing more to do for these. "selected" waits for the screening, "screening_failed" for a retry.
FINAL_STATUSES = ("discarded", "screened_out", "cases_created", "no_case_found")
AWAITING_SCREENING = ("selected", "screening_failed")
AWAITING_EXTRACTION = ("screened_in", "extraction_failed")


class ArticleState(TypedDict):
    article_id: int
    search_run_id: int
    pdf_url: str | None  # "": the article has no PDF; None: not known, read it again
    stop: bool  # a step failed: the article is not judged and is tried again later
    duplicate_pause_id: NotRequired[int | None]
    resumed_duplicate_pause_id: NotRequired[int | None]
    review_flow_version: NotRequired[int]
    clinical_pause_id: NotRequired[int | None]
    resumed_clinical_pause_id: NotRequired[int | None]


def monitored_products(deps: Deps) -> list[ProductTerms]:
    with deps.session() as db:
        return [
            ProductTerms(p.id, (p.active_ingredient, *p.brand_names, *p.synonyms))
            for p in db.scalars(select(Product).order_by(Product.id))
        ]


def _fetch(deps: Deps, state: ArticleState) -> dict:
    started = time.monotonic()
    article_id, run_id = state["article_id"], state["search_run_id"]
    # No transaction stays open while the scraper works.
    with deps.session() as db:
        article = db.get_one(Article, article_id)
        if article.storage_path and (deps.storage_path / article.storage_path).is_file():
            return {"stop": False}
        source = db.get_one(Source, article.source_id)
        ref = SourceRef(id=source.id, url=source.url or "", adapter=source.adapter or "")
        url = article.url or ""
        year = min(max(article.publication_year or article.discovered_at.year, 1900), 2100)

    def duration() -> int:
        return int((time.monotonic() - started) * 1000)

    try:
        pdf_url = state["pdf_url"]
        if pdf_url is None:
            pdf_url = deps.scraper.article(ref, url).pdf_url or ""
        # PDF first: only it gives pages and positions (ADR 0011).
        kind = "pdf" if pdf_url else "html"
        folder = f"source-{ref.id}"  # source names are not unique or path safe (ADR 0007)
        download = deps.scraper.download(ref, pdf_url or url, folder, year, article_id, kind)
        # The year of the folder may differ when an earlier attempt computed another one.
        parts = download.path.split("/")
        if parts[:2] != ["raw", folder] or parts[-1] != f"{article_id}.{kind}" or len(parts) != 4:
            raise ScraperError("Unexpected storage path from the scraper")
    except ScraperError as error:
        with deps.session() as db:
            db.get_one(Article, article_id).status = "fetch_failed"
            record_event(
                db,
                Event(
                    actor_type="agent",
                    action="article.fetch_failed",
                    article_id=article_id,
                    search_run_id=run_id,
                    reason=str(error),
                    agent_details=AgentDetails(duration_ms=duration(), outcome="failed"),
                ),
            )
            db.commit()
        return {"stop": True}

    with deps.session() as db:
        article = db.get_one(Article, article_id)
        article.storage_path, article.sha256 = download.path, download.sha256
        article.status = "fetched"
        record_event(
            db,
            Event(
                actor_type="agent",
                action="article.fetched",
                article_id=article_id,
                search_run_id=run_id,
                new_value={
                    "path": download.path,
                    "url": download.consulted_url,
                    "size": download.size,
                    "already_saved": download.already_saved,
                },
                agent_details=AgentDetails(
                    output_hash=download.sha256, duration_ms=duration(), outcome="succeeded"
                ),
            ),
        )
        db.commit()
    return {"stop": False}


def _extract_text(deps: Deps, state: ArticleState) -> dict:
    article_id = state["article_id"]
    with deps.session() as db:
        status = db.get_one(Article, article_id).status
    waiting = ("text_extracted", *AWAITING_SCREENING, *AWAITING_EXTRACTION)
    if status in waiting and _extracted(deps, article_id).is_file():
        return {"stop": False}
    with deps.session() as db:
        try:
            extract_article(db, article_id, deps.storage_path, deps.ocr, state["search_run_id"])
        except Exception:
            db.rollback()
            # extract_article records its failures; anything it could not record goes up.
            if db.get_one(Article, article_id).status != "text_extraction_failed":
                raise
            return {"stop": True}
    return {"stop": False}


def _extracted(deps: Deps, article_id: int):
    return deps.storage_path / "extracted" / f"{article_id}.json"


def _keyword_prefilter(deps: Deps, state: ArticleState) -> dict:
    started = time.monotonic()
    article_id = state["article_id"]
    with deps.session() as db:
        if db.get_one(Article, article_id).status in (*AWAITING_SCREENING, *AWAITING_EXTRACTION):
            return {"stop": False}  # already selected: the product list is not applied again
    products = monitored_products(deps)
    if not products:  # deleted while the search ran: judge nothing, discard nothing
        return {"stop": True}
    data = _extracted(deps, article_id).read_bytes()
    text = ExtractedArticle.model_validate_json(data)
    with deps.session() as db:
        article = db.get_one(Article, article_id)
        matches = find_products(
            "\n".join([article.title, *(block.text for block in text.blocks)]), products
        )
        article.status = status = "selected" if matches else "discarded"
        terms = ", ".join(sorted({str(match["term"]) for match in matches}))
        record_event(
            db,
            Event(
                actor_type="agent",
                action=f"article.{article.status}",
                article_id=article_id,
                search_run_id=state["search_run_id"],
                new_value={"matches": matches, "products_hash": products_hash(products)},
                reason=f"Monitored products named: {terms}"
                if matches
                else "No monitored product, brand name or synonym is named",
                agent_details=AgentDetails(
                    input_hash=hashlib.sha256(data).hexdigest(),
                    duration_ms=int((time.monotonic() - started) * 1000),
                    outcome="succeeded",
                ),
            ),
        )
        db.commit()
    return {"stop": status != "selected"}


def _llm_screening(deps: Deps, state: ArticleState) -> dict:
    """Without SCREENING_ENABLED nothing is sent and the article stays "selected" (ADR 0014)."""
    article_id = state["article_id"]
    with deps.session() as db:
        if db.get_one(Article, article_id).status in AWAITING_EXTRACTION:
            return {"stop": False}  # already screened in
    if not deps.screening_enabled:
        return {"stop": True}
    products = monitored_products(deps)
    if not products:
        return {"stop": True}
    # shortcut: the count is not locked; safe because the worker runs one task at a time.
    with deps.session() as db:
        judged = db.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.search_run_id == state["search_run_id"],
                AuditEvent.action.in_(("article.screened", "article.screening_failed")),
            )
        )
    if judged >= Settings().screening_max_articles_per_search:
        return {
            "stop": True
        }  # the article stays "selected" and waits for the next search (ADR 0031)
    text = ExtractedArticle.model_validate_json(_extracted(deps, article_id).read_bytes())
    # Only an article judged relevant goes on to the extraction.
    return {"stop": not screen_article(deps, article_id, state["search_run_id"], products, text)}


def _case_extraction(deps: Deps, state: ArticleState) -> dict:
    """Without EXTRACTION_ENABLED (and the screening) the article stays "screened_in" (ADR 0015)."""
    article_id = state["article_id"]
    if not deps.extraction_active:
        return {"stop": True}
    with deps.session() as db:
        if db.get_one(Article, article_id).status not in AWAITING_EXTRACTION:
            return {"stop": True}  # screened out, or the screening did not judge it
    products = monitored_products(deps)
    if not products:
        return {"stop": True}
    text = ExtractedArticle.model_validate_json(_extracted(deps, article_id).read_bytes())
    extract_cases(deps, article_id, state["search_run_id"], products, text)
    return {"stop": True}


def _article_dedup(deps: Deps, state: ArticleState) -> dict:
    with deps.session() as db:
        check_article(db, state["article_id"], state["search_run_id"], deps.indexing_enabled)
    return {"stop": False}


def _prepare_review(deps: Deps, state: ArticleState) -> dict:
    return {
        "duplicate_pause_id": prepare_pause(
            deps.session, state["article_id"], state["search_run_id"]
        )
    }


def _review_duplicates(state: ArticleState) -> dict:
    pause_id = state["duplicate_pause_id"]
    response = interrupt({"pause_id": pause_id})
    if response != {"pause_id": pause_id}:
        raise ValueError("Incompatible duplicate review generation")
    return {"resumed_duplicate_pause_id": pause_id}


def _review_approval(state: ArticleState) -> dict:
    pause_id = state["clinical_pause_id"]
    response = interrupt({"pause_id": pause_id})
    if response != {"pause_id": pause_id}:
        raise ValueError("Incompatible clinical review generation")
    return {"resumed_clinical_pause_id": pause_id}


def _after_duplicates(state: ArticleState) -> str:
    return "prepare_clinical_review" if state.get("review_flow_version") == 2 else END


def build_graph(deps: Deps) -> StateGraph:
    graph = StateGraph(ArticleState)
    graph.add_node("fetch", lambda state: _fetch(deps, state))
    graph.add_node("extract_text", lambda state: _extract_text(deps, state))
    graph.add_node("article_dedup", lambda state: _article_dedup(deps, state))
    graph.add_node("keyword_prefilter", lambda state: _keyword_prefilter(deps, state))
    graph.add_node("llm_screening", lambda state: _llm_screening(deps, state))
    graph.add_node("case_extraction", lambda state: _case_extraction(deps, state))
    graph.add_node("prepare_duplicate_review", lambda state: _prepare_review(deps, state))
    graph.add_node("review_duplicates", _review_duplicates)
    graph.add_node(
        "prepare_clinical_review",
        lambda state: {
            "clinical_pause_id": prepare_clinical_pause(
                deps.session, state["article_id"], state["search_run_id"]
            )
        },
    )
    graph.add_node("review_approval", _review_approval)
    graph.add_edge(START, "fetch")
    steps = (
        ("fetch", "extract_text"),
        ("extract_text", "article_dedup"),
        ("article_dedup", "keyword_prefilter"),
        ("keyword_prefilter", "llm_screening"),
        ("llm_screening", "case_extraction"),
    )
    for node, following in steps:
        stop_at = END if node in {"fetch", "extract_text"} else "prepare_duplicate_review"
        graph.add_conditional_edges(
            node,
            lambda state, following=following, stop_at=stop_at: (
                stop_at if state["stop"] else following
            ),
            [following, stop_at],
        )
    graph.add_edge("case_extraction", "prepare_duplicate_review")
    graph.add_conditional_edges(
        "prepare_duplicate_review",
        lambda state: (
            "review_duplicates" if state["duplicate_pause_id"] else _after_duplicates(state)
        ),
        ["review_duplicates", "prepare_clinical_review", END],
    )
    graph.add_conditional_edges(
        "review_duplicates", _after_duplicates, ["prepare_clinical_review", END]
    )
    graph.add_conditional_edges(
        "prepare_clinical_review",
        lambda state: "review_approval" if state["clinical_pause_id"] else END,
        ["review_approval", END],
    )
    graph.add_edge("review_approval", END)
    return graph


@contextmanager
def checkpointer() -> Iterator[PostgresSaver]:
    """On its own connection, with the application role. The tables come from migration 0007."""
    url = Settings().database_url.set(drivername="postgresql")
    with psycopg.connect(
        url.render_as_string(hide_password=False),
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row,
    ) as connection:
        yield PostgresSaver(connection)


def process_article(deps: Deps, article_id: int, run_id: int, pdf_url: str | None) -> None:
    with deps.session() as db:
        if db.get(Article, article_id) is None or db.get(SearchRun, run_id) is None:
            return
    with checkpointer() as saver, graph_execution(saver, article_id, run_id) as claimed:
        if not claimed:
            return
        with deps.session() as db:
            run = db.get_one(SearchRun, run_id)
            article = db.get(Article, article_id)
            if article is None:
                return
            if run.finished_at is not None or db.scalar(active_pause(article_id)):
                return
            if article.status in FINAL_STATUSES:
                return
            if article.status in AWAITING_SCREENING and not deps.screening_enabled:
                return
            if article.status in AWAITING_EXTRACTION and not deps.extraction_active:
                return
        state = ArticleState(
            article_id=article_id,
            search_run_id=run_id,
            pdf_url=pdf_url,
            stop=False,
            duplicate_pause_id=None,
            resumed_duplicate_pause_id=None,
            review_flow_version=2 if deps.clinical_review_enabled else 1,
            clinical_pause_id=None,
            resumed_clinical_pause_id=None,
        )
        graph = build_graph(deps).compile(checkpointer=saver)
        config = {"configurable": {"thread_id": str(article_id)}}
        graph.invoke(state, config, durability="sync")
        snapshot = graph.get_state(config)
        if pause_id := snapshot.values.get("duplicate_pause_id"):
            update_checkpoint(deps.session, pause_id, None, snapshot)
        if pause_id := snapshot.values.get("clinical_pause_id"):
            update_checkpoint(deps.session, pause_id, None, snapshot)


def resume_duplicate_review(deps: Deps) -> None:
    claim = claim_pause(deps.session)
    if claim is None:
        recover_review_boundary(deps)
        return
    pause_id, article_id, run_id, lease = claim
    try:
        with checkpointer() as saver, graph_execution(saver, article_id, run_id) as claimed:
            if not claimed:
                defer_pause(deps.session, pause_id, lease, "checkpoint_session_busy", busy=True)
                return
            graph = build_graph(deps).compile(checkpointer=saver)
            reconcile(
                deps.session,
                graph,
                {"configurable": {"thread_id": str(article_id)}},
                pause_id,
                lease,
            )
    except Exception as error:
        defer_pause(deps.session, pause_id, lease, type(error).__name__)


def recover_review_boundary(deps: Deps) -> None:
    """Recover a crashed task at the T23 boundary. Earlier clinical nodes retain search retry."""
    with deps.session() as db:
        orphan = db.execute(ORPHAN).first()
    if orphan is None:
        return
    article_id, run_id, backend_pid, backend_start = orphan
    with (
        checkpointer() as saver,
        graph_execution(saver, article_id, run_id, orphan=(backend_pid, backend_start)) as claimed,
    ):
        if not claimed:
            return
        with deps.session() as db:
            # A pause can have been registered between the orphan scan and the claim.
            if db.scalar(active_pause(article_id)):
                return
            article = db.get(Article, article_id)
            if article is None:
                return
        config = {"configurable": {"thread_id": str(article_id)}}
        graph = build_graph(deps).compile(checkpointer=saver)
        snapshot = graph.get_state(config)
        boundary = {
            "prepare_duplicate_review",
            "review_duplicates",
            "prepare_clinical_review",
            "review_approval",
        }
        if article.status in {"cases_created", "no_case_found"}:
            boundary.add("case_extraction")
        if (
            snapshot.values.get("search_run_id") != run_id
            or snapshot.interrupts
            or not set(snapshot.next) & boundary
        ):
            return
        graph.invoke(None, config, durability="sync")
        snapshot = graph.get_state(config)
        if pause_id := snapshot.values.get("duplicate_pause_id"):
            update_checkpoint(deps.session, pause_id, None, snapshot)
        if pause_id := snapshot.values.get("clinical_pause_id"):
            update_checkpoint(deps.session, pause_id, None, snapshot)
