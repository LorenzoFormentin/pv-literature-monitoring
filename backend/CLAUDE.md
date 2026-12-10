# backend – conventions

- FastAPI app in `app/`, agent (LangGraph graph, nodes, LLM/embedding providers) in `agent/`, versioned prompts in
  `agent/prompts/`. Worker = same image, different command (Celery + beat).
- Python 3.12, typed code, Pydantic v2 for every API schema and every LLM output.
- SQLAlchemy 2 style (`select()`, typed `Mapped[...]`); schema changes only via Alembic migrations (owner role).
  The app connects with the app role: never UPDATE/DELETE `audit_events`.
- Models in `app/models.py` must match the migrations (tested).
- Every state-changing endpoint and every agent node writes an audit event with `app.audit.record_event`, then
  commits both together. New actions go into the `Action` enum and `RULES`.
- Lock a row others reference with `with_for_update(key_share=True)`: a plain `FOR UPDATE` blocks their inserts.
- Celery has a 1 hour hard limit that records nothing; long tasks set their own soft limit (see `process`).
- Database tests are skipped without PostgreSQL: run them as in the root `CLAUDE.md`.
- Settings endpoints are super admin only (`app/settings_common.py`); the scraper is reached through
  `app/scraper_client.py` (ADR 0010).
- Celery tasks live in `app/worker.py`; queue them only after the database commit. State is in PostgreSQL, not in
  Celery results.
- A search = `agent/search.py` (discover, closing) + `agent/graph.py` (per-article nodes); tasks in `app/worker.py`
  (ADR 0013). Graph state holds ids and flags only, never article text. Import LangGraph only after the `agent`
  package (it turns tracing off). A checkpointer upgrade with new library migrations needs an Alembic migration.
- The screening (`agent/screening.py`) uses criteria files `agent/criteria/v<N>.json` and prompt `screening/v2` (decision `safety_information` only in the Activity log, ADR 0029), both
  by exact version (a release is a new file). It runs only with `SCREENING_ENABLED=true`. A failed call is
  `screening_failed`, never `screened_out` (ADR 0014).
- Case extraction (`agent/case_extraction.py`) reads the fields from `case_schema` (`agent/case_schema.py`) and the
  priority rules (weights, cap, thresholds) from `agent/priority_rules/v<N>.json`, used when a case is read, never
  stored (ADR 0027); it runs only with `EXTRACTION_ENABLED` and
  `SCREENING_ENABLED`. Every value has a passage resolved by the code; audit events never hold field values; seriousness
  and criterion live in `case_fields` and are copied to `cases` (ADR 0015).
- The Adverse events lists (`app/case_routes.py`, `app/case_queries.py`) are read-only and write no audit event; every
  filter, sort and search field comes from a closed list, and `%`, `_`, `\` in a search are plain text. The field values
  are read in the same statement, never per row (ADR 0016).
- The case detail (`app/case_detail.py`) is read-only too: field values are patient data, so never in a log or an error
  message; a bad id is the same fixed 404; addresses go out only if http(s) (ADR 0017).
- The dashboard (`app/dashboard_routes.py`) returns counts and source names only; the notices are decided here and
  worded in the frontend; `/cases` takes several `status` values for the work queue (ADR 0018).
- Article text comes from `app/extraction.py` (`storage/extracted/<id>.json`, blocks with page and position,
  ADR 0008).
- Text extraction and case creation enqueue Qdrant jobs in the same transaction. The worker
  polls independently of the graph and only marks a job complete after the confirmed upsert
  (ADR 0019). Use the single-record command in `infra/README.md` to requeue a record.
- Article deduplication (ADR 0020) follows text extraction. Exact checks run in the graph and semantic checks
  run from durable PostgreSQL jobs. The shipped three-mode policy is inactive until thresholds are validated.
  Candidate enrichment preserves the canonical pair, previous evidence and its provenance.
- Case deduplication (ADR 0021) runs from committed case index revisions and uses its own
  versioned inactive-by-default policy. Compare the PostgreSQL eligibility snapshot with verified
  Qdrant case points. Preserve coverage diagnostics and immutable evidence. An independent job
  explains evidence with validated references. Detection and explanation leave cases unchanged.
- External services (LLM, embeddings, OCR, scraper) only through their interfaces; tests mock them, no network.
- Models are used only through `agent/providers.py` (adapter in `agent/azure.py`). Outputs subclass `LLMOutput`;
  prompts are loaded by exact version (`agent/prompt_registry.py`): a released prompt gets a new `v<N>.md`, not an edit.
  A failed call means "not judged", never "no case" (ADR 0012). Tests use `tests/fakes.py`.
- Settings from environment (`.env`); no secrets or absolute paths in code.
- `uv add <pkg>` for deps (commit `uv.lock`); `uv run ruff check . && uv run ruff format . && uv run pytest`.


## Duplicate review (T23)

Use app/duplicate_rules.py for clinical visibility and exclusion eligibility. Keep case
writes, evidence writers and decisions under the same sorted case-lock protocol. Decision,
exclusion, audit and pause recheck commit together. All graph entry points use the checkpoint
session registration. See ADR 0022 for recovery and the T24 boundary.

## Clinical review (T24)

Use the shared effective-value projection for clinical corrections and the T23 case lock
and eligibility predicates for mutations. Word reports render a fixed approved revision,
and clinical choices and report work commit together. See ADR 0023 for retry and rollout.

## Notifications (T25)

Stage notification work in the domain transaction. Eligibility observations use T23's
shared projection and T25-only serialization. Keep publication, delivery and work
completion in one PostgreSQL transaction. Follow ADR 0024 for silent activation and recovery.

## Activity log and exports (T26)

Use the versioned projection for live queries, snapshot capture and access revalidation. Keep raw
audit payloads internal. Captures use a fresh PostgreSQL REPEATABLE READ session with bounded work.
Keep artifact claims separate by format and verify bytes and commit audit before download.
See ADR 0025 and the operational recovery instructions in `infra/README.md`.

## Golden set and evaluation (T28)

`evaluation/` holds the golden set format, operator sheets, metrics, calibration proposals and prompt regression
(ADR 0030). It is deliberately not in `.dockerignore` or the `Dockerfile`: run it mounted read-only into a one-off
worker (`infra/README.md`). The tools read the database and never write it, never edit a configuration file, and
write real golden data only under `STORAGE_PATH/golden/`. Only synthetic sets go in git (`tests/golden/`).
Synthetic results are a "synthetic baseline". `agent_details` may carry `input_tokens` / `output_tokens`; the
Activity log projection must not read them without a new version.

## Field similarity of case pairs (T32)

`agent/case_similarity.py: field_similarities` gives equal weight to every active `case_schema` field (one
cosine per field filled in both cases, then the mean). `process_comparison` computes it for new pairs only,
after `compare_cases` and before the write transaction (no lock during the network call), and `persist` writes it
once on insert. It is information only: never use it in detection, scoring or decisions. A service error leaves
`fields_compared` null ("Not computed"), never 0. See ADR 0032.

## Demo data (T33)

`demo/` fills only a separate stack `lm-demo` with invented data (ADR 0033). It is not in the image:
`infra/docker-compose.demo.yml` mounts it, like `evaluation/` it stays out of `.dockerignore`. The agent part runs the
real discovery, graph, closing and indexing on local stand-ins (`demo/local.py`, no network); operator actions go
through the HTTP API; case pairs through `case_dedup.persist`. When a node, an API body or the case schema changes,
run `tests/test_demo_data.py`: it loads the whole demo on a new database and checks the lists, the Dashboard, the four
"Similarity" states, the report and that a second load changes nothing.
