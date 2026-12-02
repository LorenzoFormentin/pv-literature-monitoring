# Ticket progress

Updated at the end of every ticket. Plan: `PIANO_IMPLEMENTAZIONE.md` §10.

| Ticket | Status | PR | Notes |
|---|---|---|---|
| T01 Monorepo, CLAUDE.md, CI | Done | #1 | Libraries added beyond the plan: uvicorn, httpx, typescript-eslint, eslint-plugin-react-hooks, eslint-config-prettier, globals (approval pending) |
| T02 docker-compose base services | In review | see PR | postgres, qdrant, redis, ocr healthy; ADR 0002 |
| T03 Multi-arch and memory verification | Plan proposed, awaiting OK | – | |

## Open points

- `docs/design/`: Figma exports missing (TODO(info-mancante)).
- Exact Azure OpenAI deployment name and region (TODO(info-mancante)), needed before T13.
- Exclusion criteria and priority rules still undefined (TODO(info-mancante)).
- Windows (WSL2) has not been tested yet: T03.
