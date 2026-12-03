# frontend – conventions

- Vite + React + TypeScript (strict). No design decisions: every screen follows the Figma (see root CLAUDE.md
  for the source order). No styles, CSS frameworks or UI libraries until the design is applied.
- Do not implement screens yet; only technical structure (routing, API client, role handling) with
  unstyled placeholders.
- API client is generated from the backend OpenAPI schema; section visibility is driven by the role the
  backend returns.
- Sign-in (T10) is minimal: one passphrase field and a role dropdown (`user` / `superadmin`), nothing else. Look
  and layout still come from the Figma. API: `POST /auth/login`, `GET /auth/me`, `POST /auth/logout` (ADR 0005).
- All UI text in English; app name "Literature Monitoring".
- Vitest only for logic (`src/lib/**`), not for rendering.
- `npm run lint` (ESLint + Prettier check), `npm run format`, `npm run typecheck`, `npm test`.
