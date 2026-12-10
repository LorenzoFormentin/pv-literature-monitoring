# ADR 0034: Clinical Teal is the design source

Date: 2026-12-10 · Status: accepted (requester decision) · Ticket: T34

## Context

The screens followed the Figma "v3 · Literature Monitoring" and its exports in `docs/design/`. The requester had a
new design made ("Clinical Teal": tokens, components and a clickable prototype) and asked to apply it to the whole
frontend, graphics only.

## Decision

| # | Decision | Why |
|---|---|---|
| 1 | Clinical Teal replaces the Figma as the source for colors, typography, spacing, components and navigation. The earlier exports stay as history | Requester decision |
| 2 | The design package lives in `docs/design/clinical-teal/` on each machine and is **not committed** | Requester decision; the repository is public |
| 3 | Graphics only: no change to API, data model or behaviour of the workflows. What the prototype shows and the app does not have is listed in `docs/T34_DESIGN_GAPS.md` | Features need their own tickets |
| 4 | The app keeps what it has and the prototype lacks (breadcrumb, "Sample data" badge, evidence details, late duplicates) | Removing information is not a graphic change |
| 5 | Inter Tight is bundled (`@fontsource-variable/inter-tight`) in place of Inter | No calls to external font services |
| 6 | The layout adapts down to a 375 px phone: slide-in menu, tables stacked as records | Part of the new design; replaces the earlier "no phone layout" rule |
| 7 | Sign-in shows the two roles as radio buttons with a short description, no longer a dropdown | Part of the new design |

## Consequences

- Colors live only in `frontend/src/styles/tokens.css`; token names were kept so existing styles follow the new values.
- A developer without the design folder can read the result in the code, but cannot compare with the prototype.
- Not verified: Windows, Safari and Firefox, a screen reader, and screens with large volumes of real data.
