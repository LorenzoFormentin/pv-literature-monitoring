# Literature Monitoring – CLAUDE.md

Prototype (DEV only) that automates monitoring of local pharmacovigilance literature, human-in-the-loop:
the AI agent searches, fetches, reads, filters, deduplicates and extracts; the operator confirms possible
duplicates and approves/rejects cases. **Source of truth: `docs/PIANO_IMPLEMENTAZIONE.md` (v1.3).**
If a request conflicts with the plan, stop and ask.

## Start here (new developer or new Claude session)

1. Read this file, then `docs/PROGRESS.md` (ticket status, PRs, open points), then the plan (tickets in §10).
2. Read the `CLAUDE.md` of the folder you work in (`backend/`, `frontend/`, `scraper/`), `infra/README.md` and the
   ADRs in `docs/adr/` (why things are as they are; add one for each new decision).
3. Check the real state, do not trust notes about it: `git log --oneline -5`, `gh pr list --state all`.

**State on 2026-12-10:** T01-T33 are done and merged (last: T31-T32 in PR #33, T32 "Similarity" in PR #34, T33 in PR #35; T32 is used twice).
T13, T15, T16, T29 and T30 are **not verified against Azure**; T14 and the T12 adapters are **not verified on a real
source**. T28 adds the golden set format, operator sheets, plan §11 metrics, an end-to-end test on a
synthetic set and manual calibration tools in `backend/evaluation/` (ADR 0030); the calibration on an annotated golden
set is T28b.
Works today: stack, database with append-only audit, demo sign-in, scheduled/manual search running the agent graph
(discover, fetch, extract text, keyword pre-filter, LLM screening, case extraction; ADR 0013–0015), adapters `ojs`
(AIPO), `zadig` and `ars_toscana` (ADR 0011, 0028) with `infra/scripts/seed.sh`, LLM and embedding providers with
versioned prompts (ADR 0012), Settings, Dashboard, Adverse events lists and case detail (ADR 0016–0018), Qdrant
indexing (ADR 0019), article and case duplicate candidates (ADR 0020, 0021), duplicate review and graph resume
(ADR 0022), clinical review and Word report (ADR 0023), notifications (ADR 0024), Activity log and exports (ADR 0025),
Help guides and DEV support tickets (ADR 0026), computed priority (ADR 0027), search window since the last search and
screening `safety_information` (ADR 0029), a "Similarity" column in the Duplicates list (T32, ADR 0032), invented demo data for a separate stack `lm-demo` (T33, ADR 0033; `infra/README.md` "Demo data"), the Clinical Teal look of the whole frontend (T34, in review, ADR 0034). Screening, extraction, indexing, case explanations and synthetic approval
ship **off** (`.env.example` flags false); the requester states that the terms of use, the data processing agreement
and the EU region are confirmed, but nothing was verified by a real run yet. The article dedup thresholds are null and
the case dedup policy is inactive until T28b. The screening criteria and the 16 case fields are placeholders.
**Next:** T28 real checks one at a time with the requester's OK (`check_azure`, adapters, a limited first search,
embeddings and dedup; procedure in `infra/README.md`), then T28b.

| Missing information | Needed before |
|---|---|
| Monitored products for real use (DEV uses the active substances from `seed.sh`) | Real use |
| A successful `check_azure` on the requester's machine and the context length of the deployment | Real screening |
| Screening exclusion criteria (v1 has none) and PV team decision on non-case safety information and special situations | Real use of the screening |
| Definitive case fields, priority rules, how to count cases, and day zero (discovery or publication, time zone) with the QPPV | `EXTRACTION_ENABLED=true` |
| Functional ratification of the prototype `excluded_duplicate` workflow | T23 |
| Annotated golden set (annotators, reviewer, size, how it is shared) | T28b calibration |
| Confirmation that the data processing agreement covers up to 16 case fields sent to the embeddings service (T32, ADR 0032; before: 4 fields, ADR 0019) | `INDEXING_ENABLED=true` with an active case policy |
| Patient data retention and erasure (plan 12) | Real use |
| Two ADRs carry number 0030 (`0030-crawler-limits.md`, `0030-golden-set-and-evaluation.md`): renumber one in a separate docs PR (requester: as 0031; note that 0031 is already used by `0031-model-endpoints-and-limits.md`) | Next docs PR |

## How to work with the team

- The team may write in Italian: answer in their language. Everything in the repo stays in English.
- Propose a plan and **wait for an explicit OK** before starting a ticket or making a choice the plan does not cover.
- Keep documentation current in the same PR: `docs/PROGRESS.md`, ADRs, the `CLAUDE.md` files, `infra/README.md`.
  Always write down in the corresponding files **what was done and why**, later corrections included.
- Smallest complete change: reuse before adding, no unrequested features, a small test for non-trivial logic. A
  deliberate limit gets a `shortcut: <limit>, <when to upgrade>` comment. Never cut validation at trust boundaries,
  data-loss handling, security or accessibility.
- End each summary with what was not checked and the risks.

## Architecture (one container per service, docker compose)

frontend (React) → backend (FastAPI) → worker (same image, Celery + beat on Redis, runs the LangGraph agent)
→ scraper (Crawl4AI, one adapter per source) → ocr (docling-serve CPU) · postgres 17 · qdrant · redis
(mailpit only in R3). Storage = bind-mounted local folder, path from `infra/.env` (`STORAGE_PATH`). LLM/embeddings are external
(Azure OpenAI). Details: plan §3, §6, §7.

## Commands

| What | Command |
|---|---|
| Start stack | Once: `cp infra/.env.example infra/.env` and `infra/scripts/init-storage.sh`. Then `docker compose -f infra/docker-compose.yml up -d --wait --build` (postgres, migrate, backend, frontend on http://localhost:5173, worker, scraper, qdrant, redis, ocr) |
| Stop / reset | `docker compose -f infra/docker-compose.yml down` / `infra/scripts/reset.sh` (asks for confirmation, wipes volumes) |
| Storage folders | `infra/scripts/init-storage.sh` |
| Backend lint/test | `cd backend && uv run ruff check . && uv run ruff format --check . && uv run pytest` |
| Scraper lint/test | `cd scraper && uv run ruff check . && uv run ruff format --check . && uv run pytest` |
| Frontend lint/test | `cd frontend && npm run lint && npm run typecheck && npm test` |
| Migrations | Run by the `migrate` service at every start; by hand: `docker compose -f infra/docker-compose.yml run --rm migrate` |
| Seed | `infra/scripts/seed.sh` *(placeholder, nothing to seed yet)* |
| Hooks | `pre-commit install` once; `pre-commit run --all-files` |

### Full backend tests

Without a database the integration tests are **skipped**, so a plain `uv run pytest` can pass while they would fail.
This runs everything on a throwaway database (repo root; the stack may stay up). On Windows use WSL, or Git Bash
after `export MSYS_NO_PATHCONV=1` with `$(pwd -W)` in place of `$PWD`:

```sh
export POSTGRES_PORT=55432
verify() { docker compose -p lm-verify --env-file infra/.env.example -f infra/docker-compose.yml "$@"; }
verify up -d --wait postgres
docker run --rm --network lm-verify_default -v "$PWD:/repo:ro" -w /repo/backend \
  -e UV_PROJECT_ENVIRONMENT=/tmp/venv -e RUFF_CACHE_DIR=/tmp/ruff -e PYTHONDONTWRITEBYTECODE=1 \
  -e DB_HOST=postgres -e DB_NAME=literature_monitoring -e DB_USER=lm_app -e DB_PASSWORD=change-me \
  -e TEST_DB_OWNER_USER=lm_owner -e TEST_DB_OWNER_PASSWORD=change-me \
  ghcr.io/astral-sh/uv:python3.12-bookworm-slim \
  sh -c 'uv sync --locked -q && uv run ruff check . && uv run ruff format --check . && uv run pytest -p no:cacheprovider'
verify down -v          # removes only the lm-verify project, never the DEV data
unset POSTGRES_PORT
```

## Pitfalls

- `infra/.env` is not in git: each machine creates its own. Sign-in stays disabled until `JWT_SECRET` has at least
  32 characters. Changing database passwords after the first start needs `reset.sh` (wipes the data).
- After changing code, rebuild: `up -d --wait --build`. Docker needs about 10 GB of RAM.
- Audit events written during manual tests on the DEV database are permanent (only a reset removes them).
- Never edit a migration that is already merged: add a new one.
- `backend/.dockerignore` is an allowlist: a new folder (e.g. `agent/` once imported) must be added there and in
  the `Dockerfile`. CI does not build the images.
- After an API change regenerate `frontend/openapi.json` and the types (`frontend/CLAUDE.md`), or a test fails.
- OCR is kept light on purpose (3g, 5 pages at a time, ADR 0008): do not raise its memory without asking.
- Known unfixed problems are listed under "Open points" in `docs/PROGRESS.md`.

## Fixed tech choices (do not change without asking)

Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2 · uv (`pyproject.toml` + `uv.lock`) · ruff (lint + format)
· pytest · Vite + React + TypeScript · Node 22 LTS + npm (`package-lock.json`) · ESLint flat config + Prettier
· Vitest (logic only) · pre-commit · GitHub Actions on every PR. LangGraph with Postgres checkpointer, one thread
per article. Any library not in the plan or here: propose it and wait for approval.

## Non-negotiable constraints

- **Everything in English** (UI, code, docs). App name "Literature Monitoring"; no country references in the UI.
- **DEV only**: no PRD config, no e-signature, no Azure migration.
- **Multi-platform**: Windows (Docker Desktop + WSL2) and macOS Apple Silicon. Multi-arch images only
  (amd64 + arm64), relative paths, LF endings via `.gitattributes`.
- **LLM**: GPT-6 Luna family + `text-embedding-3-large` on Azure OpenAI, always behind `LLMProvider` /
  `EmbeddingProvider`. Deployment name, endpoint, API version only in `.env`.
- **OCR**: Docling (docling-serve) behind `OcrClient`, so plan B (PyMuPDF + Tesseract) can swap in.
- **AI traceability**: every LLM output is Pydantic-validated JSON and stores model, prompt version and the
  article passage (page + position) it comes from. Prompts are versioned files in `backend/agent/prompts/`.
- **Deduplication**: weights + threshold fixed in a code config file (not editable from UI). Every match becomes
  a "possible duplicate". T21 explains article matches from recorded evidence. T22 explains case matches with an LLM
  and compares against incoming and approved cases.
- **Undefined criteria**: screening exclusion criteria and priority rules are not defined. Do NOT default to ICSR
  minimum criteria; use `TODO(info-mancante): ...` placeholders. Case form fields are configurable (`case_schema`).
- **Auth (demo)**: single passphrase from `.env` + role choice (`user` / `superadmin`); JWT in httpOnly cookie.
- **Secrets**: never in code or commits. Only `infra/.env` (gitignored), documented in `infra/.env.example`.
- **Missing info** (case form, criteria, priority rules, source URLs, design screens, Azure credentials):
  never invent it; mark `TODO(info-mancante): ...` and ask.

## Frontend = Clinical Teal design, no design decisions

Layout, components, colors, typography, spacing and navigation come only from the design (ADR 0034). Source:
`docs/design/clinical-teal/` (`DESIGN.md` and the prototype). The folder is **not committed**: ask the requester for
it. The Figma and the other exports in `docs/design/` describe the previous look.

What the prototype shows and the app does not have is listed in `docs/T34_DESIGN_GAPS.md`: do not add those features
without a ticket.
Missing material for a screen → technical structure only with plain placeholders, and ask.
Always responsive (no fixed sizes, down to 375 px) and modular (small, structured React components, short files):
rules in `frontend/CLAUDE.md`.

## Data model

journal → article (paper) → 0..n cases. A **record** is always a possible adverse case; type and status belong
to the case, never to the article or journal. `sources` (websites) are distinct from `journals`.

## Audit trail

T24 adds versioned clinical sheets and decision references. See ADR 0023 for the DEV-only
approval setting, report recovery, clinical pauses and pending PV decisions.

T25 keeps the notification inbox separate from the audit trail. The observed eligibility
projection uses the same T23 rules. Read transitions audit the demo role and references only.
See ADR 0024 and the T25 activation procedure in `infra/README.md`.

Every agent and operator action writes an event to `audit_events` (append-only: never UPDATE/DELETE), only through
`record_event` in `backend/app/audit.py`, in the same transaction as the change. Closed action catalogue (ADR 0003);
no technical logs in it.
Two DB roles: **owner** (runs Alembic migrations) and **app** (backend + worker, no UPDATE/DELETE on
`audit_events`), plus a blocking trigger. Agent events carry `search_run_id`.

## Case type and status (separate fields, plan §7.1)

- type: `possible_adverse_case` | `possible_duplicate`
- status: `to_be_reviewed` → `in_progress` → `approved` (Word report generated, downloadable later)
  | `excluded_rejected` (reason always required) | `excluded_duplicate`
- "Not a duplicate" → type becomes `possible_adverse_case`, status stays `to_be_reviewed`.

## Working method (per ticket, plan §10, T01 → T28 in order)

1. Short plan (files, approach, tests); wait for OK if it adds a choice not covered here or in the plan.
2. Branch `feat/Txx-short-description`.
3. Implement with tests (pytest; frontend tests only on logic).
4. Verify `docker compose up` starts and tests pass.
5. Clear commits; PR with `gh` listing the ticket and verified acceptance criteria. Update `docs/PROGRESS.md`.
   - Branch from an up-to-date `main`, push to `origin`, open with `gh pr create --base main`. Never commit to
     `main` directly; a person reviews and merges.
   - A pushed branch is **not** a pull request: the `.../pull/new/<branch>` link printed by `git push` only opens
     the form. Verify with `gh pr view --json url,state,isDraft,baseRefName` (expect `OPEN`, base `main`) and give
     that `url`. If it is missing from the web list, compare `git remote -v` with this repository and check the
     list filters (merged PRs are under "Closed").
   - The repository is public: nothing confidential or personal in code, docs, commits or PR text.
6. Stop and summarize: done, open points, next ticket. While the first pilot source is missing (T08b, plan §10),
   remind the user in every summary; do not start T12 or T14 without it.

T26 uses the authorized Activity log projection and immutable export snapshots. See ADR 0025,
`docs/T26_VERIFICATION.md` and the export recovery instructions in `infra/README.md`.
