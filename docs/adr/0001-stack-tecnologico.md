# ADR 0001 – Technology stack

- Status: accepted
- Date: 2026-12-02
- Source: `docs/PIANO_IMPLEMENTAZIONE.md` v1.1, §2–§4

## Context

Local, containerized prototype (DEV only) for monitoring local pharmacovigilance literature with a
human-in-the-loop AI agent. Several developers on Windows and macOS, development mainly with Claude Code.

## Decisions

| Area | Decision |
|---|---|
| Deployment | One container per service via docker compose: frontend, backend, worker, scraper, ocr, postgres, qdrant, redis (mailpit optional, R3). DEV only. |
| Platforms | Windows (Docker Desktop + WSL2) and macOS Apple Silicon; multi-arch images (amd64 + arm64); relative paths; LF via `.gitattributes`. |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2. |
| Worker | Same image as backend; Celery + beat with Redis. Search runs on schedule or on demand. |
| Agent | LangGraph, PostgreSQL checkpointer, one thread per article. |
| LLM / embeddings | GPT-6 Luna family + `text-embedding-3-large` on Azure OpenAI, behind `LLMProvider` / `EmbeddingProvider`. Deployment name, endpoint, API version in `.env` (TODO(info-mancante): exact name and region). |
| OCR | Docling via docling-serve (CPU) behind `OcrClient`; plan B PyMuPDF + Tesseract. |
| Scraper | Crawl4AI, one adapter per source. |
| Databases | PostgreSQL 17 (relational, audit trail, checkpoints) and Qdrant (vectors), separate. |
| Storage | Bind-mounted local folder, path in `.env`. |
| Audit trail | Append-only `audit_events`; owner role for migrations, app role without UPDATE/DELETE; blocking trigger. |
| Deduplication | Two levels (article, case), weighted score with fixed weights/threshold in code, LLM explanation; every match is a "possible duplicate" for the operator. |
| Auth | Demo passphrase + role (`user` / `superadmin`), JWT in httpOnly cookie. |
| Frontend | Vite + React + TypeScript; design exclusively from Figma; UI in English. |

## Tooling

| Area | Choice |
|---|---|
| Python deps | uv (`pyproject.toml` + `uv.lock`) for backend and scraper |
| Python lint/format | ruff |
| Python tests | pytest |
| Node | Node 22 LTS, npm (`package-lock.json`) |
| Frontend lint/format | ESLint (flat config) + Prettier |
| Frontend tests | Vitest, logic only |
| Hooks | pre-commit (ruff, Prettier, ESLint) |
| CI | GitHub Actions: lint + test of backend, scraper, frontend on every PR |

## Additional libraries (approved 2026-12-03)

Backend: `uvicorn`, `psycopg[binary]`, `pydantic-settings`; dev: `httpx`. Frontend dev: `typescript-eslint`,
`eslint-plugin-react-hooks`, `eslint-config-prettier`, `globals`. T06: `PyJWT`. T07: `celery[redis]` (Celery is in the plan).

## Out of scope

PRD environment, electronic signature, Azure migration, frontend design decisions.

## Consequences

New libraries outside this ADR and the plan require explicit approval. Heavy images (Docling, Crawl4AI) must
be verified on both architectures in T03.
