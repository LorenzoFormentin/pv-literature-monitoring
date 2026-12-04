# Literature Monitoring – CLAUDE.md

Prototype (DEV only) that automates monitoring of local pharmacovigilance literature, human-in-the-loop:
the AI agent searches, fetches, reads, filters, deduplicates and extracts; the operator confirms possible
duplicates and approves/rejects cases. **Source of truth: `docs/PIANO_IMPLEMENTAZIONE.md` (v1.3).**
If a request conflicts with the plan, stop and ask.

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
  a "possible duplicate" with an LLM explanation. Compare against all cases (incoming and approved).
- **Undefined criteria**: screening exclusion criteria and priority rules are not defined. Do NOT default to ICSR
  minimum criteria; use `TODO(info-mancante): ...` placeholders. Case form fields are configurable (`case_schema`).
- **Auth (demo)**: single passphrase from `.env` + role choice (`user` / `superadmin`); JWT in httpOnly cookie.
- **Secrets**: never in code or commits. Only `infra/.env` (gitignored), documented in `infra/.env.example`.
- **Missing info** (case form, criteria, priority rules, source URLs, Figma screens, Azure credentials):
  never invent it; mark `TODO(info-mancante): ...` and ask.

## Frontend = Figma, no design decisions

Layout, components, colors, typography, spacing and navigation come only from the design. Sources, in order:
1. exported screens in `docs/design/`;
2. Figma "PV Letteratura locale – UI", page "v3 · Literature Monitoring"
   (https://www.figma.com/design/IipRmESwuAr3K75UWxJs4w) via Figma MCP — low rate limit, only for details the
   exports lack.

Screens are being built from T10 on. The Figma may still change: structure and navigation first, details not final.
Missing material for a screen → technical structure only with plain placeholders, and ask.
Always responsive (no fixed sizes, Figma proportions) and modular (small, structured React components, short files):
rules in `frontend/CLAUDE.md`.

## Data model

journal → article (paper) → 0..n cases. A **record** is always a possible adverse case; type and status belong
to the case, never to the article or journal. `sources` (websites) are distinct from `journals`.

## Audit trail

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
5. Clear commits; PR with `gh` listing the ticket and verified acceptance criteria.
6. Stop and summarize: done, open points, next ticket. While the first pilot source is missing (T08b, plan §10),
   remind the user in every summary; do not start T12 or T14 without it.
