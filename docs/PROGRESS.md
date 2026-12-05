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
| T09 OCR client and text storage | Done | #9 | Docling behind `OcrClient`, `storage/extracted/<id>.json` with positions, worker job and audit events; PDFs read 5 pages at a time (OCR limit 3g); HTML cleaned; verified on a 187-page report; ADR 0008 |
| T10 Frontend skeleton, sign-in and navigation | Done | #10 | Every Figma screen as a route with sample data; sign-in and roles work against the API; `frontend` container on 5173; ADR 0009 |
| T11 Settings: sources, links and products | In review | see PR | API and screens for sources, products, search frequency and manual start; ADR 0010; verified on Windows (stack, tests, browser); not run on macOS |

## Reminder: pilot source (T08b)

**Needed before T12 and T14** (plan §10). Missing: archive URL, terms of use, article language
(TODO(info-mancante)).

## Open points

- Tables with rotated or merged headers lose their column structure in the extracted text; handle before T16.
- Scans longer than 45 pages not run to the end under the 3g OCR limit.
- Related-item lists inside a page's main element survive the HTML cleaning; narrow per source (T08b).
- Settings: source dialog, monitored products and search card have no Figma screen: provisional structure (ADR 0010).
- Source type and access values are provisional (ADR 0010): to confirm with the team.
- macOS: run the stack and the tests after T11 (verified on Windows only).
- Frontend: apart from sign-in and Settings (sources, products, search), pages show sample data; guide texts (T27), real case form fields and criteria are TODO(info-mancante).
- Exact Azure OpenAI deployment name and region (TODO(info-mancante)), needed before T13.
- Exclusion criteria and priority rules still undefined (TODO(info-mancante)).
- Windows: stack and backend tests re-run on 2026-12-05 (after T05 to T11, all passed). Text extraction with real
  documents and the OCR memory measurement were not repeated.
- Repository audit (2026-12-04): fixed on the T10 branch the unrecorded long extraction, the search run lock, the
  hidden active filter, lint after a build and the Markdown write and hash. Still open: unreachable `robots.txt` answering 500, silent sign-out failure, absolute
  `STORAGE_PATH` in `init-storage.sh`, no image build in CI, `apiUrl` helper to remove.
- Duplicate confirmed: final case status `excluded_duplicate` to be confirmed with the team before T23 (plan 12).
