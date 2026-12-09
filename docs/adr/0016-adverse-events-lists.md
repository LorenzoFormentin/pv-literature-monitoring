# ADR 0016 – Adverse events: the three lists (API and UI)

- Status: accepted, **provisional**; the screens were **not tried in a browser** (see "Verified")
- Date: 2026-12-06
- Ticket: T17

## Context

Plan §9.1 asks for three views of the cases, read-only, for both roles: by journal and by article (aggregates) and by
event (a list of cases), with filters, search, column sorting and paging. The cases come from T16 (ADR 0015); the
detail, approval and edits come later (T18 onwards). The data are in `cases`, `articles`, `journals`, `sources` and
`case_fields`: **no new table, no migration**.

## Decisions

| # | Decision | Why | To change or undo it |
|---|---|---|---|
| 1 | **Four read-only endpoints**, any signed-in role: `GET /cases` (events), `/cases/by-journal`, `/cases/by-article`, `/cases/status-counts`. Answers `{items, total, page, page_size}`. **Reads write no audit event** (ADR 0003: only actions that change something). | Plan §9.1; the trail would fill with reads. | `app/case_routes.py`, `app/case_queries.py`. |
| 2 | **Filters** (same in the three views): `type`, `status`, `priority` and `seriousness` (each with the value `not_stated`), `journal_id` (a number or `none`), `article_id`, `day_zero_from`, `day_zero_to`. Every value is an enum, a number or a date checked by the API; anything else is a 422. | Closed lists, nothing arbitrary reaches the query. | `filters()` in `case_routes.py`. |
| 3 | **Deviation from the Figma:** the Figma toolbar of the article view has a **Year** filter; it is **replaced by the day zero range** (two date fields, in all three views) because plan §9.1 asks for a day zero filter. The Figma toolbar has also a **Journal** drop-down in the event view: it is **not built**, the journal filter works from the journal list (a link with `journal_id`) and by search. A drop-down needs the list of all journals, which has no endpoint yet. | Plan over Figma where they differ; no endpoint invented. | Add `GET /journals` for the options and a drop-down in `ListToolbar`. Ask the designers about Year and day zero. |
| 4 | **Search** is a plain contains-match (`ILIKE`), at most 100 characters, with `%`, `_` and `\` treated as ordinary characters. Fields: title, authors, journal name (all views); in the event view also active substance and reported term. **The case number is accepted as `AE-0029`, `ae29` or `29`.** A blank search means no search. No full-text search, no index. | Simple, predictable; a case number is what people type. | Full-text search with an index when the volume needs it. |
| 5 | **Sorting** only by a list of columns per view (a closed `Literal`); a second fixed criterion makes the order stable. Priority sorts high, medium, low, not stated; seriousness serious, non-serious, not stated; empty values go last. | No column from the request. | `*_SORTS` in `case_queries.py`. |
| 6 | **Paging:** `page` from 1, `page_size` 1–100 (25 by default). The totals are counted by the database. | Bounded answers. | `MAX_PAGE_SIZE`. |
| 7 | **Aggregates.** By journal: articles, events, events per status, latest day zero, origin. By article: authors, year, journal, events per status, latest day zero. **The filters apply to the cases first, then they are grouped**, so a status filter changes the counts. The numbers on the tabs of the page (`/cases/status-counts`) ignore the status filter and keep the others. | Counts that match what is listed. | – |
| 8 | **Articles with no journal** (`journal_id` null) form one group, "Journal not stated" (`journal_id` null in the answer); `journal_id=none` selects it. | Nothing is hidden; no invented journal. | Fix the journal at discovery (T14). |
| 9 | **Origin of a journal ("Journal · subscription").** A journal has no type or access: they belong to the **source** (`sources.source_type`, `access_type`) of each article. In the journal view, if the articles of a journal come from sources with different values the answer says `mixed_kinds` and the screen shows **"Mixed"**; otherwise the common value. Missing values show "Not stated". In the event view each row carries the origin of its own article. | A journal can have articles from several sources (confirmed in the T17 review). | – |
| 10 | **Values.** Seriousness: three levels or not stated (null); priority: `high`, `medium`, `low`, computed when read and empty for a closed case (both changed by ADR 0027). Type and status as in ADR 0015. "Not stated" is shown, never "Non-serious" for an unknown value. | The article may say nothing (ADR 0015). | – |
| 11 | **What a row shows.** Only what the Figma shows: case number (`AE-0029` is the database id, padded), active substance and reported term, article title, journal, type, status, priority, seriousness, day zero. The two field values come from **one statement** (two sub-selects joined to the cases, operator value over model value), not one query per row; a test counts the statements. No age, sex, dose, outcome, passage or reporter. | Patient data stay out of the lists. | – |
| 12 | **The address holds the state of a list** (`view`, `q`, filters, `sort`, `dir`, `page`): links can be shared and the back button works. The search text goes to the address after 300 ms. A stale answer that arrives after a newer one is ignored (`useResource`). | Usability; correctness when typing fast. | – |
| 13 | **`DataTable` has a server mode** (order and page given by the API); without it the other tables behave as before. `recordFilters.ts` and `EventsTable` stayed for the dashboard queue, still sample data *(removed in T19, ADR 0018)*; `groupCases` is removed (no user left). | Smallest change. | – |
| 14 | **No detail until T18, and never sample data for a real case.** *(T18, ADR 0017: the detail now reads the API; the guard covers only `/approve`, `/approved` and `/duplicates/:id`.)* Lists link to `/adverse-events/<id>`, `/adverse-events/<id>/approved` and `/duplicates/<id>` with the **number** of the case. A guard (`RealCaseGuard`) on the four case routes shows **"The case detail arrives with T18"** when the address holds a number. The sample records keep their `AE-0029` style ids, which are never numbers, so **a real case 29 can never show the sample record of `AE-0029`**. The sample pages (dashboard, sample duplicates) still link to the sample records. | The sample ids look like real ids; an operator must not read invented patient data as a real case. | Remove the guard when T18 reads the case from the API. |
| 15 | **`no_case_found` articles do not appear** (the lists are of cases). | ADR 0015 open point. | Decide with the team (see the open points). |

## Open points

- **`no_case_found` is invisible** in the lists: an article judged relevant with no individual patient shows only in
  the counts of the search and the audit trail. To decide with the team.
- **Journal drop-down** and **Year** filter of the Figma are not built (decision 3).
- **Excluded cases** (`excluded_rejected`, `excluded_duplicate`) are in "All" and have no tab: the Figma has three tabs.
- **Search by the extracted text** of the article is not available.
- The **export** button stays a placeholder.
- Day zero is the UTC date (ADR 0015 open point), shown as is.

## Verified (2026-12-06, Windows)

- Backend: 27 new tests on PostgreSQL (roles, every filter, closed lists and 422, search with special characters and
  case numbers, orders, paging, aggregates, journal with no name, mixed origin, status counts, one statement per list, no
  audit event for a read).
- Frontend: lint, types and unit tests (`lib/caseList`); API types regenerated.
- Throwaway container stack with test data (removed after): the lists through the frontend proxy with a signed-in
  session, 401 without one, 422 for a column outside the list, a `%` searched as plain text, the case number
  accepted.

**Not verified:** **the screens in a browser** (no browser was available to the agent: layout, the day zero fields,
paging buttons, sorting by click, the "Mixed" label, the notice for a real case); macOS; arm64 images; large volumes
(no index was added, no timing measured).
