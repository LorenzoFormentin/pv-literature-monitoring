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
| T08 Scraper and first adapter | Partial (see T08b) | #8 | Container, adapter interface and generic `ojs` adapter, tried on an open-access test journal; **pilot source adapter still missing**; ADR 0007 |
| T08b First pilot source adapter | **Open: waiting for the source** | — | Before T12 and T14 |
| T09 OCR client and text storage | In review | see PR | Docling behind `OcrClient`, `storage/extracted/<id>.json` with positions, worker job and audit events; ADR 0008 |

## Reminder: pilot source (T08b)

**Needed before T12 and T14** (plan §10). Missing: archive URL, terms of use, article language
(TODO(info-mancante)).

## Open points

- HTML articles: the scraper Markdown includes menus and other page chrome; decide how to filter it before T14/T15
  without losing article text.
- `docs/design/`: Figma exports missing (TODO(info-mancante)).
- Exact Azure OpenAI deployment name and region (TODO(info-mancante)), needed before T13.
- Exclusion criteria and priority rules still undefined (TODO(info-mancante)).
- Windows: re-run the stack and the tests after T05 to T09 (verified on macOS only).
- Duplicate confirmed: final case status `excluded_duplicate` to be confirmed with the team before T23 (plan 12).
