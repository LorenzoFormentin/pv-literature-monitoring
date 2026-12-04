# ADR 0009 – Frontend structure (T10)

Status: accepted

## Decision

- **Libraries:** React Router for navigation, `openapi-typescript` (dev) for API types, Inter bundled with
  `@fontsource-variable/inter`. CSS Modules and Figma variables in `src/styles/tokens.css`; no UI library.
  `openapi-typescript` declares TypeScript 5 as peer; an `overrides` entry lets it use our TypeScript 6.
- **Layout:** `components/ui` (shared pieces), `components/layout` (shell), `features/<section>` (pages),
  `lib` (logic, tested), `mocks` (sample data until each API exists).
- **Same origin:** Vite forwards `/api` to the backend (dev server and `preview`), so the httpOnly cookie needs no
  CORS. The `frontend` container (Node 22, 256m) builds the app and serves it with `vite preview` on port 5173.
- **API contract:** `frontend/openapi.json` is committed; a backend test fails when it differs from the API.
- **Roles:** pages are hidden by the role from `/auth/me`; the backend remains the authority.

## What T10 does not do

Everything except sign-in, sign-out and navigation shows fictional sample data from the Figma ("Sample data" badge).
Actions either stay disabled or say that nothing is saved.

## Differences from the Figma

Sign-in uses passphrase and role instead of SSO; logo "LM" everywhere; filters are native drop-downs and the date
range filter is missing; the account menu (sign out) is added; no global search; icons are the Figma SVGs.
