# Ticket progress

Updated at the end of every ticket. Plan: `PIANO_IMPLEMENTAZIONE.md` §10.

| Ticket | Status | PR | Notes |
|---|---|---|---|
| T01 Monorepo, CLAUDE.md, CI | Done | #1 | Libraries added beyond the plan: uvicorn, httpx, typescript-eslint, eslint-plugin-react-hooks, eslint-config-prettier, globals (approval pending) |
| T02 docker-compose base services | Done | #2 | postgres, qdrant, redis, ocr healthy; ADR 0002 |
| T03 Multi-arch and memory verification | In review | see PR | Images are amd64 + arm64; docling peak 3.0 GiB (limit 4g) on Windows; macOS not measured |
| T04 Backend, database and initial migrations | Verified locally | — | PostgreSQL 17 role tests, migrations, API health and storage writes passed on Windows |

## Open points

- `docs/design/`: Figma exports missing (TODO(info-mancante)).
- Exact Azure OpenAI deployment name and region (TODO(info-mancante)), needed before T13.
- Exclusion criteria and priority rules still undefined (TODO(info-mancante)).
- macOS Apple Silicon: run the platform check in `infra/README.md` and add the figures to ADR 0002.
- Language of the source articles to be confirmed, to check the OCR engine settings (TODO(info-mancante)), before T09.
