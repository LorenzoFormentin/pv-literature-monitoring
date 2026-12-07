# ADR 0018 – Dashboard: numbers, last search, notices and work queue

- Status: accepted, **provisional**; the screens were **not tried in a browser** (see "Verified")
- Date: 2026-12-06
- Ticket: T19

## Context

Plan §9.1 (Dashboard, both roles): cases per status, duplicates to check, last searches and errors, a work queue
ordered by priority; the ticket adds "notices". The Figma (screen 02) has four cards and the queue; it has no notice.
The cases come from T16, the lists from T17 (ADR 0016) and the detail from T18 (ADR 0017). The approval date
arrives with T24.

## Decisions

| # | Decision | Why | To change or undo it |
|---|---|---|---|
| 1 | **One new endpoint, `GET /dashboard`** (both roles, no audit event, no migration), and the queue is the existing **`GET /cases`**: **two calls per page**. The answer holds `to_be_reviewed`, `to_be_reviewed_duplicates`, `in_progress`, `last_search` and `notices`: **counts and source names only, no patient data**. The counts reuse `status_counts` of T17 (once with no filter, once for `possible_duplicate`). | Smallest change; the numbers cannot differ from the lists. | `app/dashboard_routes.py`. |
| 2 | **The `status` filter of `/cases` takes several values** (`?status=to_be_reviewed&status=in_progress`). One value works as before; an unknown one is a 422. | "Open" is two statuses; no second endpoint, no duplicated code. | `Filters.status` in `app/case_queries.py`. |
| 3 | **Work queue = the event list of T17** with the open statuses and the order by priority as the **defaults** of the page (`QUEUE_DEFAULTS`); search, type, status, priority, seriousness, day zero, order and paging work as in the list, and the state is kept in the address of the dashboard. The Status menu offers "To be reviewed" and "In progress"; "All" means both. Rows open the detail like the list (`caseLink`). The columns are shared (`eventColumns.tsx`). | No second table to keep in step. | `features/dashboard/WorkQueue.tsx`. |
| 4 | **Removed code:** the sample `WorkQueue`, `EventsTable`, `recordFilters.ts` and `mocks/dashboard.ts`. A search of the code showed that only the dashboard used them (the sample Duplicates page uses `mocks/cases`, which stays; ADR 0016 had said `recordFilters` stayed for the dashboard). | No dead code. | `git revert` of the T19 frontend commit. |
| 5 | **"Last crawler run"** is the **most recent search by start time, whatever its outcome**: running, failed, interrupted or finished. Value: the start time; below, the day, the outcome if it did not succeed, the **new articles** and the sources that failed. **Running: "Running", started at …, and no number**, because the counts are written when the search ends. **No search: "—", "No search yet".** | The operator needs the latest state. | `lastSearchStat` in `lib/dashboard.ts`. |
| 6 | **Deviation from the Figma: "N new articles" instead of "N articles read".** The system counts the articles a search **registers as new** (`counts.new_articles`), not all it read. | Nothing invented; no count of articles read exists. | Add a count of articles read to the search counts, then change the label. |
| 7 | **"Approved this week" shows "—" and "Available when approval arrives"**, with a `TODO(info-mancante)` in the code. No number and nothing in the API, because the approval date is created by T24. | A made-up figure would mislead. | T24 adds the date; then add the count to `/dashboard` and the card. |
| 8 | **Times are UTC and say so** ("07:00", "26 Nov 2026 UTC", "Started 07:00 UTC"). | No time zone is configured anywhere yet (day zero is UTC too, ADR 0015). | `timeOf`, `dayOf`. |
| 9 | **Notices: the backend decides which ones, the frontend writes the words** (`lib/dashboard.ts`, one line each, three levels). Only facts the system already records: **search failed** (error) or **interrupted** (warning) — the last finished search; **search in progress** (info); **sources that failed** in the last finished search, named (warning, from the `source.consulted` events); **articles waiting for the screening / the extraction** (info); **articles to be tried again** after a failed screening or extraction (warning). Order: errors, warnings, info. With nothing to say there is no notice. No notice invents a rule or a message of the team. **No banner exists in the Figma**: the style is plain (`Banner`, existing colours): `TODO(info-mancante)` for the designers. | Plan names them only in the title of T19. | `_notices()` and `noticeText`. |
| 10 | **"Waiting" notices are provisional.** With the stages switched off they stay visible for a long time. They are **informative (not a warning), one line**, and say "which is switched off" only if the **last finished search** recorded the stage as off (`counts.screening_enabled`, `extraction_enabled`); with no search the text does not say it. **To remove them:** delete the two entries `awaiting_screening` and `awaiting_extraction` in `_notices()` and in `noticeText` (and the two codes), or show them only for the super admin. | The backend does not read the worker's flags (ADR 0014, 0015). | As written. |
| 11 | **Setup notices — "no active source" and "no monitored product" — only for the super admin**, because only the super admin can act on them (Settings, ADR 0010). The other notices are for both roles (plan §9.1). | A user cannot do anything about them. | `_notices()` (`role`). |
| 12 | **The "Sample data" banner no longer appears on the dashboard** (`""` in `REAL_PAGES`): every part of the page reads the API. `ListStatus` gets a "Retry" button (also on the lists of T17). | Banner honest; errors recoverable. | `lib/breadcrumbs.ts`. |
| 13 | **Not changed:** the "Activity log" button and the bell (T25, T26). | Out of scope. | – |

## Open points

- **Articles read:** only new articles are counted (decision 6).
- **Approved this week** has no number until T24 (decision 7).
- **Notices:** no Figma design; the "waiting" notices are provisional (decision 10); the setup notices are for the
  super admin only (decision 11).
- **Stage flags** come from the last finished search, not from the worker's current setting.
- **Time zone:** UTC everywhere; the team has not chosen one.
- **Notices about sources** use the last finished search only; a source that fails once is named until the next
  search ends.

## Verified (2026-12-06, Windows)

- Backend: tests on PostgreSQL for the roles and 401, the numbers and the duplicate split, the last search (finished,
  failed, running, none), every notice, the setup notices by role, order and silence, the keys of the answer, no audit
  event, and several statuses on `/cases`.
- Frontend: lint, types and unit tests of `lib/dashboard` (texts, last search, cards, queue query) and of the banner
  rule.
- Throwaway container stack (removed): an empty database (no notice for a user; the two setup notices for a super
  admin) and one with test data (numbers, last search, "switched off" notice, queue by priority).

On 2026-12-07 the operator confirmed demo sign-in and opening the Dashboard in a browser.

**Still open:** layout of the notices and cards, the queue toolbar and paging, retry, the text on
narrow windows, macOS, and arm64 images.
