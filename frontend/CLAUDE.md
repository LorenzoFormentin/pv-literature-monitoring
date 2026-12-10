# frontend – conventions

## Design

- Vite + React + TypeScript (strict). Everything visual follows the Figma (source order in the root CLAUDE.md).
  Colors, type and spacing come from its variables, kept as CSS custom properties in one tokens file: no
  hardcoded colors elsewhere.
- The Figma may still change: build page structure and navigation first, do not treat details as final, and keep
  every screen easy to rearrange. Missing material → `TODO(info-mancante)` and ask.
- Sign-in differs from the Figma on purpose: its "company SSO" button is only an example. Keep the card layout and
  use one passphrase field and a role dropdown (`user` / `superadmin`). API: `POST /auth/login`, `GET /auth/me`,
  `POST /auth/logout` (ADR 0005).

## Responsive, always

- No fixed sizes: never set widths or heights in px for layout. Keep the Figma proportions with `fr`, `%`, `rem`,
  `minmax()`, `clamp()`, flex and grid; content decides heights. Hairline borders (1px) are fine.
- Pages and elements adapt to their content and to the window: grids wrap, side panels drop below, wide tables
  scroll inside their own box. No dedicated narrow-screen (phone) layout is required.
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
  exclusion options and review versions (ADR 0022). The Duplicates "Similarity" cell comes from
  `lib/duplicateSimilarity.ts` (four states, ADR 0032). The Dashboard reads the API
  (`lib/dashboard.ts`; its work queue is the T17 event list with `QUEUE_DEFAULTS`); times are shown in UTC (ADR 0018).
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
- T26 uses API-backed activity rows and filters in the URL. Poll only an active export and abort
  requests when its view closes or the authenticated role changes. Download the chosen format
  and artifact version through the API. Clinical report links use the existing T24 view.

- T27 Help follows design export 14. Maintain the five typed guide entries against the current routes, role checks and flags. The support form keeps its draft and replay key in memory. See ADR 0026.
