# scraper – conventions

- Small Python service using Crawl4AI. One adapter per source (archive URL, table-of-contents selectors,
  rules to find article PDF/HTML); sources are configured in Settings, not hardcoded.
- Downloads go to the bind-mounted storage: `storage/raw/<source>/<year>/<article_id>.(pdf|html)`.
- Returns article metadata: title, authors, journal, year, volume, pages, DOI, URL, date.
- Real source URLs are `TODO(info-mancante)` until provided; never invent them.
- Tests use saved HTML fixtures, no network.
- `uv add <pkg>` for deps (commit `uv.lock`); `uv run ruff check . && uv run ruff format . && uv run pytest`.
