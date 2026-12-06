# ADR 0013 – Agent graph and search run (discover → fetch → extract_text → keyword_prefilter)

- Status: accepted; **not verified on a real source**
- Date: 2026-12-05
- Ticket: T14

## Context

T14 replaces the placeholder search job (ADR 0006) with the first nodes of plan §6. No model is called: the first node
that does is `llm_screening` (T15). `article_dedup` (node 4) belongs to T21.

## Deviation from the plan

**`discover` (plan §6, node 1) runs outside the graph**, once per search, before the per-article threads. A thread is
named after its article, so the article has to exist before its thread starts. The plan document is not changed. To
undo it: a second graph per source, with its own thread naming.

## Decisions

| # | Decision | Why | To change or undo it |
|---|---|---|---|
| 1 | `langgraph` 1.2 and `langgraph-checkpoint-postgres` 3.2 (approved). `agent/__init__.py` turns **LangSmith tracing off** and sets **strict msgpack**, whatever the environment says. | No data leaves the machine by tracing; a stored checkpoint cannot make the process load arbitrary types. | `agent/__init__.py`. Import LangGraph only after the `agent` package. |
| 2 | Checkpoint tables are created by **migration 0007**, with the library's SQL copied in; `setup()` is never called. | The application role cannot create objects. | A new library version with new migrations needs a new Alembic migration; a test fails until then. |
| 3 | **One article per source and URL** (migration 0008). It stops with a clear error if duplicates exist, deleting nothing. | A search must not register the same article twice. | Downgrade 0008. |
| 4 | One thread per article (`thread_id` = article id). The state holds **only ids and flags**. Every node can run again and skips what is done; a new search starts the thread from the beginning. | Article text and personal data must not end up in checkpoints. | `ArticleState` in `agent/graph.py`. |
| 5 | Queue: `search.run` (discover) → one `article.process` per article → `search.finish`, **queued last**, which counts and closes the run. | One transaction and one task per article; a failure stops that article only. | It relies on first in, first out **with one worker and concurrency 1** (ADR 0006): raising either needs another way to detect the end. |
| 6 | `worker_prefetch_multiplier=1` and Redis `visibility_timeout` 12 h. | A task waiting behind a long one would otherwise be delivered twice after 1 hour. | `app/worker.py`. |
| 7 | Soft limits: `search.run` 50 minutes, `article.process` 6 hours. No transaction stays open during network or OCR work. | Large scans (ADR 0008). | Constants in `app/worker.py`; measure on a real source. |
| 8 | A run is **stale after 7 hours without a new audit event** (before: 1 hour after its start). | One article may keep the OCR busy for 6 hours. | `STALE_AFTER` in `app/search_runs.py`. |
| 9 | At worker start every open run is closed with outcome **`interrupted`**, including one queued and not yet picked up. Interrupted and failed runs do not count for the schedule. | With a single worker nothing can still be working on them; only real hangs wait 7 hours. | `close_interrupted_runs`. |
| 10 | Without monitored products a search started by hand **fails immediately and no source is contacted**; a **scheduled one is not created**: a log warning, no audit event. | Every article would be discarded. A failed scheduled run is retried every hour, so creating it would add two permanent audit events each time (decided in review of PR #15). | `start_search`, `check_schedule`. |
| 11 | Window: `app_settings.search_window_months`, default 12, no screen. Date used: `publication_date`; if only the year is known, 31 December **for the comparison only** (never stored); no date: included. | A missed case costs more than noise; no invented dates (ADR 0011). | `agent/discover.py`. |
| 12 | Issues are read in the order of the page, **stopping after two in a row with nothing inside the window**. Only the first archive page is read. | Supplements and issues out of order. | `ISSUES_OUTSIDE_BEFORE_STOPPING` (`shortcut:` comment). |
| 13 | Articles outside the window are only counted, not registered. | They are not part of the monitoring. | Their metadata is read again at every search. |
| 14 | **PDF** is downloaded; the HTML page only if the article has no PDF. A downloaded original is not downloaded again. Folder `raw/source-<id>/<year>/`; without a year, the year of discovery. | Page and position (ADR 0011); source names are not unique or path safe. | `_fetch` in `agent/graph.py`; provenance rules in ADR 0007. |
| 15 | Articles left unfinished or failed are taken again by the next search. | Errors are often temporary. | No retry cap yet, see "Limits". |
| 16 | `keyword_prefilter`: active ingredients, brand names and synonyms; ignores case and accents, whole words, spaces and hyphens equivalent, words split at a line end rejoined; searches title and the whole text, bibliography included. | Recall first; no model. | `agent/prefilter.py`. Plurals and derived adjectives are **not** found: add them as synonyms. |
| 17 | `article.selected` / `article.discarded` record the matches and a **hash of the product list used**. | Discarded articles can be found again when the products change. | See "Limits". |
| 18 | Statuses: `discovered → fetched → text_extracted → selected \| discarded`, plus `fetch_failed` and `text_extraction_failed`. | A failed article is not judged: it is never "discarded". | – |
| 19 | New audit action **`article.fetch_failed`** (approved; ADR 0003). The graph calls `extract_article`, so extraction events are the existing ones. | Every node leaves a trace. | `app/audit.py`. |

## Changed in T15 (ADR 0014)

`selected` is no longer a final status: it waits for the screening. New statuses `screened_in`, `screened_out` and
`screening_failed`; the counts of a run gained the screening keys and `awaiting_screening`, and `not_judged` no longer
counts the selected ones.

T16 (ADR 0015) added the statuses `cases_created`, `no_case_found` and `extraction_failed`.

## Run outcome and counts

`failed` if no active source could be consulted (even when articles left from earlier searches were processed) or if
there are no products; `interrupted` as above; otherwise `succeeded`, **also when some sources or articles failed**:
read the counts `sources`, `sources_failed`, `new_articles`, `selected`, `discarded`, `not_judged` (articles of the
consulted sources without a judgement, earlier searches included).

## Limits

- **Deadline: first real search by 31 December 2026.** From 1 January 2027 a 12-month window excludes articles that
  carry only the year 2025. The pilot source does this for articles that went online in July 2026 (ADR 0011): they
  would never be registered. If the date cannot be met, decide before the first search another date for that source or
  a longer window.
- **Discarded articles are not judged again** when products are added. To decide before real use.
- With no monitored products, scheduled searches stop **without any trace in the application**: only the worker log
  says why (decision 10).
- A permanently broken article is retried at every search, with no cap.
- An unexpected error outside the handled ones (database, disk) leaves no article event; the article counts as
  `not_judged`.
- Checkpoints are never deleted and grow with every search of an article.
- Resetting the database but keeping the storage reuses article ids: an existing file from another URL gives 409 and
  the article fails. Empty `storage/raw/` and `storage/extracted/` together with a reset.

## Verified (2026-12-05, Windows)

- Backend tests on PostgreSQL, with the real checkpointer; scraper and OCR simulated; all names invented.
- Throwaway container stack: real OCR on an invented one-page PDF, article selected, checkpoints written; a source on
  the reserved domain `.invalid` recorded as failed; an open run closed as `interrupted` by a worker restart.
- Worker memory, limit 512 MiB: about 170 MiB idle with the libraries loaded (before the first search), peak about
  306 MiB with that one article, no out-of-memory kill. Backend about 117 MiB.

**Not verified:** any real source (no request was made to the pilot source), whether the pilot PDF has the same bytes
at every download, long documents through the graph, macOS, arm64 images.

**Before T15:** the first real search, once the terms of use are confirmed and the products are given. First check:
download the pilot PDF twice and compare the SHA-256.
