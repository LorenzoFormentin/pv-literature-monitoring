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
| 3 | No change to backend, API or data model. First pass graphics only; the requester then asked (2026-12-10) for the structure, content and logic of the prototype too, applied where the existing API and data allow (rows 8-12). The rest is listed in `docs/T34_DESIGN_GAPS.md` | Requester decision; new data and endpoints need their own tickets |
| 4 | The app keeps what it has and the prototype lacks (breadcrumb, "Sample data" badge, evidence details, late duplicates) | Removing information is not a graphic change |
| 5 | Inter Tight is bundled (`@fontsource-variable/inter-tight`) in place of Inter | No calls to external font services |
| 6 | The layout adapts down to a 375 px phone: slide-in menu, tables stacked as records | Part of the new design; replaces the earlier "no phone layout" rule |
| 7 | Sign-in shows the two roles as radio buttons with a short description, no longer a dropdown | Part of the new design |

| 8 | Case detail: marked passages, article, abstract, record with "Confirm seriousness", "Why it was flagged". The full field list stays, closed, at the bottom | The prototype has no field list; hiding values of a case that cannot be opened as a draft would lose information |
| 9 | Report draft: one card per section with the values in editable inputs, source chip and quote, "Edited" and "Restore AI value", approval panel with a "To confirm" list. "Removed" is an emptied field; "Unknown" and "Not applicable" stay in "Mark as…" | Keeps the correction states of ADR 0023 inside the prototype form |
| 10 | Saving stays explicit (no autosave), and opening a draft changes nothing | ADR 0023. Every save adds a sheet revision and a permanent audit event, and can schedule indexing again. Autosave needs the requester's decision |
| 11 | Active substance, reported term and MedDRA preferred term are required before approval **in the interface only**; "Unknown" counts as an answer | From the prototype. TODO(info-mancante): confirm with the definitive case form; the backend does not require them |
| 12 | Rejection offers three reason shortcuts from the prototype. Dashboard: status tiles, work queue without filters, duplicate list, latest search. Comparison: weight and outcome per field, score and plain explanation beside the decision. Approved page: report panel and "Next case" | From the prototype. The shortcuts only fill the text and are not screening criteria |

## Consequences

- Colors live only in `frontend/src/styles/tokens.css`; token names were kept so existing styles follow the new values.
- A developer without the design folder can read the result in the code, but cannot compare with the prototype.
- Not verified: Windows, Safari and Firefox, a screen reader, and screens with large volumes of real data.
