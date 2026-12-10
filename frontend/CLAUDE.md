# frontend – conventions

## Design

- Vite + React + TypeScript (strict). Everything visual follows the Clinical Teal design (root CLAUDE.md, ADR 0034).
  Colors, type and spacing are CSS custom properties in `src/styles/tokens.css`: no hardcoded colors elsewhere.
- Reuse the shared components in `src/components/ui/`; screens should not restyle buttons, badges, cards or tables.
  Status, priority and seriousness always show an icon and a text, never color alone. Icons are the SVG files in
  `src/assets/icons/`. Font: Inter Tight, bundled.
- Missing material → `TODO(info-mancante)` and ask.
- Sign-in uses one passphrase field and the role as radio buttons (`user` / `superadmin`). API: `POST /auth/login`,
  `GET /auth/me`, `POST /auth/logout` (ADR 0005).

## Responsive, always

- No fixed sizes: never set widths or heights in px for layout. Use `fr`, `%`, `rem`, `minmax()`, `clamp()`, flex and
  grid; content decides heights. Hairline borders, focus rings and effects in px are fine.
- Check down to 375 px: below 64rem the sidebar becomes a slide-in menu, below 80rem `DataTable` rows stack as records
  (each cell shows its column name), grids wrap and side panels drop below.
- The dashboard will gain more statistics: cards come from a list and the grid takes any number of them.

## Code

- Modular, simple and clean: small, well structured React components, one per file, roughly 120 lines at most.
  Pages only compose; shared pieces go in `src/components/`, section pieces in `src/features/<section>/`.
- Build a shared component the second time something repeats; no long files, no copy-paste between screens.
- Styles are co-located CSS Modules; no CSS framework or UI library. New libraries need approval.
- Sample data lives only in `src/mocks/`, never inline in components. Adverse events lists read the API
  (state in the address, `lib/caseList.ts`). The detail of a real case reads the API
  (`features/cases/detail/`, `lib/caseDetail.ts`);
  `/approve` and `/approved` read the T24 API for real case IDs (ADR 0023). The T23 comparison routes are typed
  (`/duplicates/:level/:id`), and a legacy numeric case URL filters the queue. Use backend-provided
  exclusion options and review versions (ADR 0022). Duplicates and comparison read
  `lib/pairs.ts` (one percentage or "Not computed", ADR 0034 rows 14-16). The Dashboard reads the API
  (`lib/dashboard.ts`; its work queue is the first 10 open cases, `QUEUE_QUERY`, without filters, as in the design); times are shown in UTC (ADR 0018).
- API types are generated from the backend OpenAPI schema: after an API change run, from the repo root,
  `(cd backend && uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=2, sort_keys=True))" > ../frontend/openapi.json)`,
  then `npm run api:types` here (a backend test fails while they differ); section visibility follows the role the backend returns.
- All UI text in English; app name "Literature Monitoring"; no country references.
- Accessible markup: semantic elements, labels on fields, visible focus, keyboard use.
- Vitest only for logic (`src/lib/**`), not for rendering.
- `npm run lint` (ESLint + Prettier check), `npm run format`, `npm run typecheck`, `npm test`.
- The bell uses the authenticated role inbox. Poll the count and first page, and
  retain older pages only while the first-page boundary is stable. Collective reads
  use the signed tokens for the loaded view. Serialize link-initiated reads and
  discard queued actions when the session changes. The T26 footer opens Activity log without
  marking reads. `VITE_NOTIFICATIONS_POLL_MS` defaults to 30000 in the frontend.
- The Activity log page asks the `summary` list (one row per run and per operator action, ADR 0034).
- T26 uses API-backed activity rows and filters in the URL. Poll only an active export and abort
  requests when its view closes or the authenticated role changes. Download the chosen format
  and artifact version through the API. Clinical report links use the existing T24 view.

- T27 Help follows design export 14. Maintain the five typed guide entries against the current routes, role checks and flags. The support form keeps its draft and replay key in memory. See ADR 0026.
