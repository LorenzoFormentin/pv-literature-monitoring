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
| 3 | No change to the data model (small API additions came later, rows 13-16). First pass graphics only; the requester then asked (2026-12-10) for the structure, content and logic of the prototype too, applied where the existing API and data allow (rows 8-12). The rest is listed in `docs/T34_DESIGN_GAPS.md` | Requester decision; new data and endpoints need their own tickets |
| 4 | The app keeps what it has and the prototype lacks (breadcrumb, "Sample data" badge), except where the requester asked for less (rows 8, 9, 14, 15) | Removing information needs a decision |
| 5 | Inter Tight is bundled (`@fontsource-variable/inter-tight`) in place of Inter | No calls to external font services |
| 6 | The layout adapts down to a 375 px phone: slide-in menu, tables stacked as records | Part of the new design; replaces the earlier "no phone layout" rule |
| 7 | Sign-in shows the two roles as radio buttons with a short description, no longer a dropdown | Part of the new design |
| 8 | Case detail: marked passages, article, abstract, record with "Confirm seriousness", "Why it was flagged". No list of all extracted fields (removed on the requester's request, 2026-12-10) | The prototype has none; the values are in the report draft and in the approved report |
| 9 | Report draft: one card per section with the values in editable inputs, source chip and quote, "Edited" and "Restore AI value", approval panel with a "To confirm" list. "Removed" is an emptied field. No "Mark as Unknown / Not applicable" choice (requester, 2026-12-10); values already stored that way are shown and can be overwritten. The API still accepts them (ADR 0023) | Requester: the choice served no purpose |
| 10 | Saving stays explicit (no autosave), and opening a draft changes nothing | ADR 0023. Every save adds a sheet revision and a permanent audit event, and can schedule indexing again. Autosave needs the requester's decision |
| 11 | Active substance, reported term and MedDRA preferred term are required before approval **in the interface only**; a stored "Unknown" counts as an answer | From the prototype. TODO(info-mancante): confirm with the definitive case form; the backend does not require them |
| 12 | Rejection offers three reason shortcuts from the prototype. Dashboard: status tiles, work queue without filters, duplicate list, latest search. Approved page: report panel and "Next case" | From the prototype. The shortcuts only fill the text and are not screening criteria |
| 13 | Activity log list: one row per search run (short description from its closing counts, Word and JSON buttons) and one per operator intervention (draft, approval, rejection, duplicate decision, settings). The page asks `summary=true`; the default list, the page of one search and the Word export of a date range keep every event | Requester, matching plan §5 and §9.1. Nothing is removed from the audit trail |
| 14 | Duplicates list as in the prototype: tabs To review / Confirmed / Not duplicates, substance and event, possible match, similarity bar, priority, seriousness, day zero. `/duplicates` takes `state`; rows add the clinical values and one `similarity`. The earlier filters and evidence columns are gone from the page (the API still filters) | Requester |
| 15 | Comparison as in the prototype: table with outcome and **no weights** (requester), similarity and "Why the system matched them", decision card. Outcome (Same / Similar / Different) is a word-by-word reading aid made in the browser (`lib/pairs.ts`): it decides nothing and is not the T22 evidence. Evidence details, related pairs and decision history are no longer on the page; "Case to exclude" appears only when both can be excluded, preset on the new one | Requester: follow the template |
| 16 | The percentage is the T32 field similarity, else the weighted score; for article pairs the semantic cosine. Without any of them the app says "Not computed". **Invented values exist only in the demo data** (`backend/demo/data.py`), never in the app | Requester asked to invent missing demo values; a made-up figure on real data would mislead the operator |
| 17 | The worker receives `JWT_SECRET` | Found while testing row 13: Activity log row references are keyed with it, so every export captured by the worker was refused by the backend (since T26). The demo stack also gets its own support-mail subnet so its worker can start next to DEV |

## Consequences

- Colors live only in `frontend/src/styles/tokens.css`; token names were kept so existing styles follow the new values.
- A developer without the design folder can read the result in the code, but cannot compare with the prototype.
- Not verified: Windows, Safari and Firefox, a screen reader, and screens with large volumes of real data.
- The notification panel stays a dropdown under the bell, as before T34 (requester's request), not a side drawer; `Dropdown` has no drawer mode.
