# Literature Monitoring

Prototype for automated monitoring of local pharmacovigilance literature with agentic AI (human-in-the-loop).
DEV environment only. Plan: [`docs/PIANO_IMPLEMENTAZIONE.md`](docs/PIANO_IMPLEMENTAZIONE.md). Conventions:
[`CLAUDE.md`](CLAUDE.md).

## Prerequisites

| Tool | Windows | macOS (Apple Silicon) |
|---|---|---|
| Docker Desktop | Install with the **WSL2** backend (`wsl --install`, then enable WSL2 in Docker Desktop settings). Clone the repo inside the WSL filesystem for speed. | Install Docker Desktop for Apple Silicon |
| uv | `powershell -c "irm https://astral.sh/uv/install.ps1 \| iex"` (or inside WSL: see macOS) | `brew install uv` |
| Node 22 LTS | nvm-windows or the official installer (see `.nvmrc`) | `brew install node@22` or nvm |
| GitHub CLI | `winget install GitHub.cli` | `brew install gh` |
| pre-commit | `uv tool install pre-commit` | `uv tool install pre-commit` |

## Getting started

```sh
pre-commit install
cd backend  && uv sync && uv run pytest
cd scraper  && uv sync && uv run pytest
cd frontend && npm ci && npm test
```

DEV stack (PostgreSQL, migrations, FastAPI, frontend on http://localhost:5173, Celery worker, scraper, Qdrant, Redis and OCR):

```sh
cp infra/.env.example infra/.env      # never commit infra/.env
infra/scripts/init-storage.sh         # creates the ./storage folder tree
docker compose -f infra/docker-compose.yml up -d --wait --build
```

See [`infra/README.md`](infra/README.md). On Windows run the scripts from WSL.

## Layout

`frontend/` React app · `backend/` FastAPI + `agent/` (LangGraph, prompts) · `scraper/` Crawl4AI service ·
`infra/` compose, env, scripts · `docs/` plan, ADRs, design exports · `tests/` e2e and golden set.
