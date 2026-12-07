# scraper – conventions

- API: `/toc` (issue and article links), `/article` (metadata), `/download` (original into storage, SHA-256;
  Markdown for HTML, cleaned of page chrome by `scraper/clean.py` and saved next to the original as `.md`). An adapter (`scraper/adapters/`) only parses HTML; register it in `ADAPTERS`.
- An original is never overwritten. `<id>.<kind>.url` next to it records where it came from: the same URL again is
  "already saved" (the stored file and its hash are returned), different content from another URL is 409 (ADR 0007).
- All access goes through `scraper/fetch.py`: source host only, public addresses, robots.txt, 2 s between requests.
  No database access: the worker records what was consulted (audit trail).
- Runtime packages come from the Crawl4AI base image; keep the pins in `pyproject.toml` equal to its versions.
- Small Python service using Crawl4AI. One adapter per source (archive URL, table-of-contents selectors,
  rules to find article PDF/HTML); sources are configured in Settings, not hardcoded.
- Downloads go to the bind-mounted storage: `storage/raw/<source>/<year>/<article_id>.(pdf|html)`; the worker passes
  `source-<id of the source>` as `<source>`, which stays the same if the source is renamed (T14).
- Returns article metadata: title, abstract, authors, journal, year, volume, pages, DOI, URL, date. OJS prefers
  `citation_abstract` and falls back to an HTML abstract section headed Abstract or Riassunto.
- Real source URLs are `TODO(info-mancante)` until provided; never invent them.
- Tests use saved HTML fixtures, no network.
- `uv add <pkg>` for deps (commit `uv.lock`); `uv run ruff check . && uv run ruff format . && uv run pytest`.
