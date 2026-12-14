# Ticket progress

Updated at the end of every ticket. Plan: `PIANO_IMPLEMENTAZIONE.md` §10.

| Ticket | Status | PR | Notes |
|---|---|---|---|
| T01 Monorepo, CLAUDE.md, CI | Done | #1 | Libraries added beyond the plan: uvicorn, httpx, typescript-eslint, eslint-plugin-react-hooks, eslint-config-prettier, globals (approved 2026-12-03) |
| T02 docker-compose base services | Done | #2 | postgres, qdrant, redis, ocr healthy; ADR 0002 |
| T03 Multi-arch and memory verification | Done | #3 | Images are amd64 + arm64; docling peak 3.0 GiB on Windows, 3.4 GiB on macOS (limit 4g) |
| T04 Backend, database and initial migrations | Done | #4 | Review gaps fixed on the T05 branch: ORM models, blank rejection reason, backend/migrate memory limits, memory script locale, docs |
| T05 Append-only audit trail | Done | #5 | `journals` entity added (plan v1.2); ADR 0003 and 0004; verified on macOS |
| T06 Demo sign-in | Done | #6 | Backend only: shared passphrase + role, JWT cookie, audit events; ADR 0005; screen in T10 |
| T07 Celery worker and beat | Done | #7 | Placeholder search job, scheduled and on demand, one at a time; ADR 0006 |
| T08 Scraper and first adapter | Done (pilot source in T08b) | #8 | Container, adapter interface and generic `ojs` adapter, tried on an open-access test journal; ADR 0007 |
| T08b First pilot source adapter | Done, activation waiting for the terms of use | #12 | AIPO journal with the `ojs` adapter, registered by hand and inactive; download and extraction checked on one article; verified on Windows; ADR 0011 |
| T09 OCR client and text storage | Done | #9 | Docling behind `OcrClient`, `storage/extracted/<id>.json` with positions, worker job and audit events; PDFs read 5 pages at a time (OCR limit 3g); HTML cleaned; verified on a 187-page report; ADR 0008 |
| T10 Frontend skeleton, sign-in and navigation | Done | #10 | Every Figma screen as a route with sample data; sign-in and roles work against the API; `frontend` container on 5173; ADR 0009 |
| T11 Settings: sources, links and products | Done | #11 | API and screens for sources, products, search frequency and manual start; ADR 0010; verified on Windows (stack, tests, browser); not run on macOS |
| T12 Remaining pilot source adapters | Done: `zadig` and `ars_toscana` adapters, source types `news` and `press_release`, `seed.sh` (not run against the live sites by the scraper service) | #30 | ADR 0028; terms of use stated by the requester, not verified |
| T13 LLM and embedding providers, prompt registry | Done, not verified against Azure | #14 | v1 API behind `LLMProvider` / `EmbeddingProvider`, strict structured output, versioned prompts, manual check script; tested with a simulated service; verified on Windows (stack, tests); ADR 0012 |
| T14 Agent graph: discover, fetch, extract_text, keyword_prefilter | Done, not verified on a real source | #15 | The search job runs the graph with a PostgreSQL checkpointer, one thread per article; `discover` runs outside the graph (deviation from plan §6, node 1); no model called; tested with simulated scraper and OCR, and in containers with real OCR on an invented PDF; verified on Windows; ADR 0013 |
| T15 llm_screening with versioned criteria | Done, not verified against Azure | #16 | Node after `keyword_prefilter`; criteria in versioned files (placeholder set, no criteria), prompt `screening/v1`, table `screening_results`, `SCREENING_ENABLED` default false; tested with a simulated model and in containers without Azure values; verified on Windows; ADR 0014 |
| T16 Case schema and case_extraction | Done, not verified against Azure | #17 | Node after `llm_screening`; fields in `case_schema` (16 placeholders from the Figma), cases with passages, seriousness and a placeholder priority; `EXTRACTION_ENABLED` default false; tested with a simulated model and in containers without Azure values; verified on Windows; ADR 0015 |
| T17 Adverse events: the three lists | Done, screens not tried in a browser | #18 | Read-only API (`/cases`, `by-journal`, `by-article`, `status-counts`) and the three views on it: filters, search, sort, paging; real cases never show sample detail (guard until T18); tested on PostgreSQL and in a throwaway stack; ADR 0016 |
| T18 Case detail | Done, screens not tried in a browser | #19 | `GET /cases/{id}` and the page: article data, case fields with passages and `[n]` links, screening reason, source link; Reject and Approve disabled until T24; sample pages only for sample ids; also fixes the sample data banner (T17 oversight); ADR 0017 |
| T19 Dashboard | Done | #20 | `GET /dashboard` (numbers, last search, notices) and the page on it; work queue = `/cases` with open statuses by priority; "Approved this week" has no number until T24; "new articles" instead of "articles read"; demo sign-in and opening the Dashboard verified by the operator on Windows; ADR 0018 |
| T20 Qdrant indexing | Done | #21 | Optional source abstract, transactional indexing jobs and bounded retries. Verified with synthetic records on PostgreSQL and Qdrant 1.20.3. Disabled by default. ADR 0019 |
| T21 Article duplicate candidates | Done | #22 | Exact matching and deferred semantic matching across and within runs. Pre-merge follow-up preserves deferred modes across Qdrant errors. 366 backend tests passed on Windows with isolated PostgreSQL and Qdrant. Thresholds inactive pending calibration. ADR 0020 |
| T22 Case duplicate candidates | Merged | #23 | Exact Qdrant batches, deterministic weighted scoring, immutable evidence and asynchronous explanations. 408 backend tests passed after the independent review follow-up on Windows with isolated PostgreSQL 17 and Qdrant 1.20.3, zero failed or skipped. Policy and explanations inactive by default. ADR 0021 |
| T23 Duplicate review and graph resume | Merged | #24 | Merge `526276bb5849885e243827881dc7e60731bb0fae`; CI #72 and #73 succeeded. Hybrid responsibility derives from case-creation provenance. The synthetic baseline passed 438 backend and 53 frontend tests. The prototype rules require functional ratification. ADR 0022 |
| T24 Clinical review and Word report | Merged | #25 | Merge `0a37335a2a9c2485d78ed30784e33cb144040c8a`. CI #75 and #76 passed all four jobs. The #75 backend job had 524 passes, 51 skips and zero failures. The final local run had 573 backend passes, zero failures, two POSIX skips covered by five separate Linux tests, and 55 frontend passes. See T24_VERIFICATION.md and ADR 0023. |
| T25 In-app notifications | Merged | #26 | Merge `ae3d2e79e6173fc80e4bf70be5c739dfca304f52`. CI #78 and #79 each passed all four jobs. Windows backend had 598 passes, zero failures and two POSIX skips covered by nine separate nonprivileged Linux checks. Frontend had 64 Vitest passes. CI #79 backend had 548 passes, 52 skips and zero failures. PV-team ratification remains pending. See T25_VERIFICATION.md and ADR 0024. |
| T26 Activity log and versioned exports | Merged | #27 | Merge 0c49ab928a499f4ea6b7d7b762e1679c63604c58. Post-merge CI #82 passed all four jobs (572 backend passes, 54 skips and 64 Vitest passes). Pause visibility, historical cursors, download race verification, versioned document metadata and immediate refresh. Follow-up backend had 623 passes, zero failures and three Windows skips verified separately on nonprivileged Linux. Frontend had 64 Vitest passes and Edge passed with both roles. PV ratification remains pending. See T26_VERIFICATION.md and ADR 0025. |
| T27 Help guides and email support | Implemented and verified locally | — | Five Figma guides and DEV-only Mailpit ticket workflow. See ADR 0026 and T27_VERIFICATION.md. Functional, privacy and operational decisions await PV-team ratification. |
| T29 Seriousness levels and computed priority | Done, PR #29 | — | Requester decision of 2026-12-09 (DEV). Three seriousness levels decided by the model from the event, priority = 0.6 × age (cap 15 days) + 0.4 × seriousness computed on every read for open cases, migration 0019, prompt `case_extraction/v2`, rules `v2.json`. 648 backend passes and 11 skips (as before), 67 Vitest passes. Not verified with a real model. ADR 0027. |
| T31 Crawler limits | Done | #33 | ADR 0030: minimum pause 1 s, timeouts and depth in `.env`; Zadig inactive (10 s `Crawl-delay`) |
| T32 Model endpoints and call limits | Done | #33 | PR #33 is titled "T31-T32"; this T32 number is also used by the "Similarity" row below (#34). ADR 0031: one endpoint per model, switches on in DEV, size and number limits |
|
| T22 Case duplicate candidates | Done | #23 | Exact Qdrant batches, deterministic weighted scoring, immutable evidence and asynchronous explanations. 408 backend tests passed after the independent review follow-up on Windows with isolated PostgreSQL 17 and Qdrant 1.20.3, zero failed or skipped. Policy and explanations inactive by default. ADR 0021 |
| T23 Duplicate review and graph resume | Done | #24 | Merge `526276bb5849885e243827881dc7e60731bb0fae`; CI #72 and #73 succeeded. Hybrid responsibility derives from case-creation provenance. The synthetic baseline passed 438 backend and 53 frontend tests. The prototype rules require functional ratification. ADR 0022 |
| T24 Clinical review and Word report | Done | #25 | Merge `0a37335a2a9c2485d78ed30784e33cb144040c8a`. CI #75 and #76 passed all four jobs. The #75 backend job had 524 passes, 51 skips and zero failures. The final local run had 573 backend passes, zero failures, two POSIX skips covered by five separate Linux tests, and 55 frontend passes. See T24_VERIFICATION.md and ADR 0023. |
| T25 In-app notifications | Done | #26 | Merge `ae3d2e79e6173fc80e4bf70be5c739dfca304f52`. CI #78 and #79 each passed all four jobs. Windows backend had 598 passes, zero failures and two POSIX skips covered by nine separate nonprivileged Linux checks. Frontend had 64 Vitest passes. CI #79 backend had 548 passes, 52 skips and zero failures. PV-team ratification remains pending. See T25_VERIFICATION.md and ADR 0024. |
| T26 Activity log and versioned exports | Done | #27 | Merge 0c49ab928a499f4ea6b7d7b762e1679c63604c58. Post-merge CI #82 passed all four jobs (572 backend passes, 54 skips and 64 Vitest passes). Pause visibility, historical cursors, download race verification, versioned document metadata and immediate refresh. Follow-up backend had 623 passes, zero failures and three Windows skips verified separately on nonprivileged Linux. Frontend had 64 Vitest passes and Edge passed with both roles. PV ratification remains pending. See T26_VERIFICATION.md and ADR 0025. |
| T27 Help guides and email support | Done | #28 | Five Figma guides and DEV-only Mailpit ticket workflow. See ADR 0026 and T27_VERIFICATION.md. Functional, privacy and operational decisions await PV-team ratification. |
| T29 Seriousness levels and computed priority | Done, not verified with a real model | #29 | Requester decision of 2026-12-09 (DEV). Three seriousness levels decided by the model from the event, priority = 0.6 × age (cap 15 days) + 0.4 × seriousness computed on every read for open cases, migration 0019, prompt `case_extraction/v2`, rules `v2.json`. 648 backend passes and 11 skips (as before), 67 Vitest passes. Not verified with a real model. ADR 0027. |
| T30 Window since last search, safety information, approval of real cases | Done, not verified with a real model | #31 | ADR 0029; migration 0020; screening prompt v2 |
| T32 "Similarity" column in the Duplicates list | Done | #34 | Requester's request outside the plan (T31 is taken by PR #33). Equal-weight field similarity of a case pair (one cosine per active `case_schema` field filled in both cases, then the mean), computed once when T22 detection creates the pair, under `INDEXING_ENABLED`; migration 0021; the cell shows the value, "No fields to compare", "Not computed" or "—"; detection, weighted score and decisions unchanged. ADR 0032 |
| T28 Golden set, end-to-end test, calibration tools | Done, calibration pending (T28b); real checks A1–A4 not run yet | #32 | Format `golden-set/v1` and validator, blind CSV sheets for Italian Excel, plan §11 metrics, end-to-end test on a synthetic set ("synthetic baseline"), manual calibration and prompt regression tools that only propose, optional tokens in `agent_details`, procedure for a separate local stack. ADR 0030 |
| T33 Demo data for a separate local stack | Done | #35 | Requester's request outside the plan (2026-12-10). `backend/demo/` (mounted by `infra/docker-compose.demo.yml`, not in the image) fills the stack `lm-demo` with invented data: 3 runs, 10 articles, 8 cases in every state, 2 article and 4 case pairs (the four "Similarity" states). The real discovery, graph, closing and indexing run on local stand-ins (no network); operator actions go through the API; case pairs through `case_dedup.persist` (weighted score empty: the shipped policy has no weights). Guards, idempotent marker, no new flag. Verified on `lm-demo` through the API (Word report, notifications); screens not seen in a browser. ADR 0033 |
| T34 Clinical Teal design | In review | #36 | Requester's request outside the plan (2026-12-10). New look for the whole frontend, then (second request) the structure and logic of the prototype for case detail, report draft, approved report, comparison and dashboard, then (third request) the Duplicates list and comparison and a summary Activity log, with small API additions (`summary`, `state`, `similarity`) and a fix of the run exports (worker `JWT_SECRET`, ADR 0034): tokens, Inter Tight, shared components, shell with slide-in menu and the notification panel as a dropdown under the bell (as before T34), every screen, 375 px layout. The design package stays local and uncommitted. Lint, typecheck, build and 78 Vitest passes; backend 645 passed, 63 skipped (6 tests need `git`, absent from the local test image, and run in CI); Word and JSON of a run downloaded and a pair dismissed on `lm-demo`; draft editing, save, approval with coverage acknowledgement, seriousness confirmation and the rejection dialog exercised on `lm-demo`; checked on `lm-demo` at 1440, 1280, 1024 and 375 px (no horizontal scroll, text contrast, keyboard focus). Not checked: Windows, Safari, Firefox, screen reader. Missing features: `T34_DESIGN_GAPS.md`. ADR 0034 |


T24 focused follow-ups covered Block 1 concurrency, Block 2 report recovery
and Block 3 checkpoint recovery. Block 3 moved the duplicate-to-clinical
continuation behind the durable pause lease check.
The final integrated suite and its environment are recorded in `T24_VERIFICATION.md`.

The PR #25 follow-up discloses outdated and unknown T22 product catalog
coverage and distinguishes retryable Word attempt failures from terminal ones.

## Open points

- Tables with rotated or merged headers lose their column structure in the extracted text; handle before T16.
- Scans longer than 45 pages not run to the end under the 3g OCR limit.
- Related-item lists inside a page's main element survive the HTML cleaning; on the pilot source the cookie banner,
  menus and counters stay too, in very large blocks (ADR 0011). PDF is the primary text there.
- Pilot sources: on 2026-12-10 the requester stated that the terms of use of AIPO and the T12 sources and the data
  processing agreement with an EU region are confirmed in writing (premise of T28, not verified by the agent).
- Only one pilot source (plan §1 asks for 3–5): pipeline and golden set are tested on a single OJS source with HTML
  and PDF.
- **First real search** (T14 never ran on a real source): only after the written confirmation of the pilot terms of
  use and with the monitored products. First check: download the pilot PDF twice and compare the SHA-256; a PDF whose
  bytes change keeps the first copy ("already saved", ADR 0007).
- **First search window:** the first search reads the last 12 months, the next ones only what was published after the last succeeded search (ADR 0029). The deadline of 31 December 2026 no longer applies.
- **Reassess discarded articles when the products change: decide before real use.** Each judgement records a hash of
  the product list used (ADR 0013).
- `discover` runs outside the graph: deviation from plan §6, node 1; the plan is not changed (ADR 0013).
- With no monitored products no scheduled search is created (log warning, no audit event; before, it would have failed
  every hour and filled the audit trail). A search started by hand still fails with the reason (ADR 0013). The DEV
  database has no products today.
- T14 limits: no retry cap for broken articles, checkpoints never deleted, plurals and derived adjectives not matched
  by the pre-filter (ADR 0013).
- T14 and T15: the declared article language is unreliable, do not decide anything from it (ADR 0011).
- Scraper: only the first page of an OJS archive is read; change it if the search window goes back further.
- Settings: source dialog, monitored products and search card have no Figma screen: provisional structure (ADR 0010).
- Source type and access values are provisional (ADR 0010): to confirm with the team.
- macOS: run the stack and the tests after T11, T08b, T13, T14, T15, T16, T17, T18 and T19 (verified on Windows only).
- Frontend: the criteria workflow remains sample data. Real case form fields and model criteria remain TODO(info-mancante). The fifth Help guide reports the unavailable criteria workflow.
- Exact Azure OpenAI deployment name and region, and credentials (TODO(info-mancante)): not verified against Azure.
- **Before enabling the screening** (`SCREENING_ENABLED=true`, default false; ADR 0014): run `python -m agent.check_azure`
  and confirm that structured output works with gpt-6-luna; if it does not, plan B (Chat Completions) stays isolated in
  the adapter (`backend/agent/azure.py`, ADR 0012). With the flag off the searches keep articles `selected`, and the
  summary shows them as `awaiting_screening`.
- **Before real articles reach the model** (plan 12): data processing agreement, and a deployment in an EU region or Data
  Zone, **to be confirmed by whoever creates the deployment**. Only then set `SCREENING_ENABLED=true`.
- **Screening, safety information and special situations:** v1 asks for "possible adverse events for the monitored
  products". Non-case safety information and special situations (pregnancy, overdose, medication error, off-label use,
  lack of efficacy) risk ending as `not_relevant`. **Decide with the PV team before real use**; behaviour not changed
  (ADR 0014).
- **Screening retry:** articles in `screening_failed` are sent again at every search, with no cap: errors that do not
  change (`filtered`, `refused`, `rejected`, `too_long`) repeat the cost (ADR 0014).
- **Context length** of the deployment (TODO(info-mancante)): `MAX_INPUT_CHARACTERS` is a provisional 200,000
  characters; change it after `check_azure`. `too_long` is a provisional extension of the ADR 0012 vocabulary.
- Screening: the model's reason is stored in `screening_results` and in the append-only audit trail; the prompt asks not
  to copy patient identifiers, which is not guaranteed. Articles already judged are not judged again when criteria or
  prompt change (ADR 0014).
- Screening: no real call has been made. The time limits of ADR 0013 were kept (one call is 16 minutes at worst), to
  re-check with real durations; worker memory peak 375 MiB of 512 after start.
- AI model parameters in `app_settings` (plan 7.1) are not built, and `temperature` and `reasoning_effort` are not sent
  (ADR 0012): decide after `check_azure` and the golden set (T28).
- Exclusion criteria still undefined (TODO(info-mancante)). The priority rules are a DEV decision of the requester (ADR 0027).
- **T17 and T18 screens not tried in a browser** (none available to the agent): open Adverse
  events and a case with some test data and check layout, sorting, paging, filters, the day zero fields, the passage
  references and the disabled buttons (ADR 0016, 0017).
- **T17 differs from the Figma:** the Year filter became a day zero range (plan 9.1) and the Journal drop-down is not
  built (needs an endpoint with the journals); tell the designers (ADR 0016).
- **T24** real cases use authenticated draft, decision and report APIs. Sample IDs retain their separate
  preview routes. Synthetic approval is explicitly enabled only in the verification environment (ADR 0023).
- **T18 differs from the Figma:** passages are labelled by the fields that cite them and a "Case data" card is added
  (the plan asks for the link field → passage); the abstract and the issue are not stored. Tell the designers
  (ADR 0017).
- **T19/T24:** "Approved this week" uses committed T24 decisions since Monday UTC; the card says "new articles", not "articles
  read" (not counted); the notices have no Figma design, the "waiting for screening / extraction" ones are provisional
  and the setup ones are for the super admin only; all times are UTC (ADR 0018).
- **`no_case_found`** articles are in no list (ADR 0016, ADR 0015).
- **Before enabling the extraction** (`EXTRACTION_ENABLED=true`, default false, needs `SCREENING_ENABLED=true`; ADR 0015):
  the team must define the case fields (the 16 in `case_schema` are placeholders from the Figma) and how to count cases (case series, several events or
  suspect substances). With the flag off the searches keep articles `screened_in` and the summary shows them as
  `awaiting_extraction`.
- **`day_zero`:** it is the UTC date of the discovery and can differ by one day from the local date shortly after local
  midnight. **Decide with the PV team and the QPPV** whether day zero is the discovery or the publication, and the time
  zone (ADR 0015).
- **`no_case_found`** (a screened article with no individual patient) is visible only in the counts and the audit
  trail; decide whether and where to show it (T17).
- **MedDRA preferred term** is a proposal of the model on the passage of the reported term, with no dictionary: the
  operator must confirm it (ADR 0015).
- **T24 must keep seriousness and criterion aligned:** `case_fields` is the source of truth when the operator corrects
  them, `cases.seriousness` and `cases.seriousness_criterion` are copies for filters (ADR 0015).
- Extraction: one invalid field fails the whole article, sent again at every search with no cap; very long series may
  end as `incomplete` each time (ADR 0015).
- Patient data are stored in `case_fields` (not in the audit trail): retention and erasure undefined (plan 12).
- **Worker memory** (limit 512 MiB): peaks of 317–389 MiB in repeated measurements, and one of 496 MiB not explained
  (ADR 0015). Look at it before more load; do not raise the limit without asking.
- Windows: stack and backend tests re-run on 2026-12-05 (after T05 to T11, all passed). Text extraction with real
  documents and the OCR memory measurement were not repeated.
- Repository audit (2026-12-04): fixed on the T10 branch the unrecorded long extraction, the search run lock, the
  hidden active filter, lint after a build and the Markdown write and hash. Still open: unreachable `robots.txt` answering 500, silent sign-out failure, absolute
  `STORAGE_PATH` in `init-storage.sh`, no image build in CI, `apiUrl` helper to remove.
- Duplicate confirmed: T23 uses `excluded_duplicate` provisionally after explicit selection. Functional ratification remains open (ADR 0022).

- **T21**: calibrate cosine thresholds for all three article text compositions on the golden set and verify the actual embeddings deployment. Confirm the interpretation of deterministic article explanations with the functional team if formal approval is still pending. Historical vectors without a verified profile require controlled reindexing.
- **T23** shows late candidates in the queue and signals new evidence on reviewed pairs. The fixed cutoff and rules for a future new review cycle still require functional ratification (ADR 0022).

- **T22:** calibrate weights, thresholds, clinical normalization, age and onset tolerances,
  coverage floors and primary versus extended retrieval on the golden set. Measure exact
  search, worker memory and explanation latency. Review embedding overlap with structured
  signals, structured-only scoring and low-coverage review as separate decisions. Reindex
  unverified case profiles in a controlled operation. T23 owns late review behavior and T24
  owns refresh after clinical edits. Confirm access, retention, Azure and data handling before
  operational use.

- **T28 real checks (A1–A4)** run one at a time with the requester's OK, on a separate local stack (`infra/README.md`):
  `check_azure`, the three adapters on the real sites (PDF downloaded twice), a first search in two phases (at most 30
  articles reach the model, 1.5 million input tokens), embeddings and dedup without activating anything.
- **T28b:** annotated golden set (annotators, second reviewer, size, how it is shared: TODO(info-mancante)), then the
  calibration of the three article thresholds (`title_abstract_both`, `mixed`, `title_both`), the case weights,
  threshold, coverage floors, tolerances and retrieval, with `evaluation.calibrate` (ADR 0030).
- **Tokens** are recorded in `agent_details` since T28; events of earlier runs have none. Costs in money are out of
  scope.
- **PV ratification** of T21–T30, final criteria and case fields, and patient data retention are still open.

- **T32 sends more case data to Azure:** up to 16 case fields go to the embeddings service, no longer only the 4 of
  the T20 case document (ADR 0019, ADR 0032). **Check with the requester that the data processing agreement covers
  it.** The similarity reflects the data at detection time and is not updated by later corrections. Embeddings of
  very short values (sex, age) discriminate poorly. The Figma High/Medium/Low badges, filter and sorting are not
  built: thresholds are TODO(info-mancante).
- **PR #33 (T31, crawler limits)** adds `docs/adr/0030-crawler-limits.md`, which collides with ADR 0030 of T28:
  renumber it before merging.

## Technical backlog

- **T27 Mailpit peer verification.** The fixed numeric IP and synthetic
  envelope recipient do not authenticate the server. With a wrong route or
  network attachment, an alternate peer can answer. Track enforcement of
  network/peer checks as a separate review item before any broader rollout.
  The current approval is limited to isolated DEV, synthetic data and the
  runbook preconditions.
