# ADR 0010 – Settings: sources, products and search frequency

- Status: accepted
- Date: 2026-12-05
- Ticket: T11

## Decisions

- **Super admin only:** every endpoint under `/sources`, `/products` and `/settings`, reads included. Every change
  writes its audit event in the same transaction; saving without changes writes nothing. No new audit actions.
- **Source type** `journal` | `congress_proceedings` | `bulletin` and **access** `open_access` | `subscription`.
  **Provisional values**, taken from the Figma sample data. They are Pydantic literals in the API; the database
  keeps free text, so changing them needs no migration.
- **Sources are never deleted**, only deactivated (`articles.source_id` references them). Products can be deleted:
  no table references them; the audit event keeps the old value.
- **Names** of sources and active ingredients are unique ignoring case and extra spaces (409), like journals
  (ADR 0004), with unique indexes (migration 0006). They are stored trimmed, with single spaces.
- **Activation** needs an access link, an adapter and open access: the pilot sources are open access (plan 1) and
  the scraper has no sign-in. A subscription source can be recorded, not activated. Links are http(s) only,
  without credentials.
- **Adapters** come from the scraper (`GET /adapters`) through `app/scraper_client.py` and
  `GET /sources/adapters`; the backend keeps no list. The adapter is checked against the scraper when a source
  becomes active or an active source changes adapter; if the scraper does not answer, 503. `SCRAPER_URL` sets its
  address; the backend does not depend on the scraper to start.
- **Search frequency:** `app_settings.search_frequency_days`, 1 to 365 days (a longer interval would exceed the
  12 month window of the prototype). The audit event records the effective old value (7 if never set).
- **Search by hand:** the existing `POST /search-runs`.
- **Screens without a Figma design** (source dialog, monitored products, search card, "Status" and "Actions"
  columns) are provisional structure built from the existing components.
- **Sample data:** the global badge (ADR 0009) is hidden on Sources and Model criteria; on Model criteria the
  cards that are still fictional (languages, versions) carry their own badge until T15.

## Limits

- "Last check" shows "Never" until T14 writes `last_checked_at`.
- The 12 month search window is not configurable yet (T14).
- The search job is still a placeholder (ADR 0006).
- Since T14 the search is real and writes "Last check"; the window is `app_settings.search_window_months`, still
  without a screen (ADR 0013).
- Activation checks the adapter, not that the site answers or that its terms of use allow crawling.
- Migration 0006 fails on a database that already holds names differing only in case or spaces (possible only if
  rows were inserted by hand).
