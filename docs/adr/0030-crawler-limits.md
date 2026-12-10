# ADR 0030 – Crawler limits in environment variables

Status: accepted (DEV only). Requested to make test runs short and the crawler faster.

## Decision

All values live in `infra/.env` (documented in `.env.example`, passed by `docker-compose.yml`):

| Variable | Default | Meaning |
|---|---|---|
| `SCRAPER_MIN_DELAY_SECONDS` | 1 (was 2) | Pause between two requests to one site. A higher `Crawl-delay` in `robots.txt` still wins (ADR 0007). |
| `SCRAPER_TIMEOUT_SECONDS` | 60 | The scraper's wait to load one page or file. |
| `SCRAPER_PAGE_TIMEOUT_SECONDS` | 300 | The worker's wait for one answer of the scraper (it includes the pause and queueing). Was a constant. |
| `SEARCH_MAX_ISSUES_PER_SOURCE` | 20 | List pages (issues, pages) read per source in one search. |
| `SEARCH_MAX_ARTICLES_PER_SOURCE` | 300 | New articles registered per source in one search. |

When a depth limit stops a source, `source.consulted` records `limit_reached` (`list pages` or `new articles`).
The existing rule stays: stop after two list pages in a row with nothing inside the window.

## Zadig is inactive for now

`robots.txt` of pharmaco-vigilance.eu asks for 10 s between requests, so one search of that source takes most of
an hour. It is set inactive (`seed.py` registers it inactive); `robots.txt` is **not** bypassed. Reactivate it in
Settings, or ask the site for a faster rate.

## Limits and risks

- The next search starts after the last one (ADR 0029): articles left out by a depth limit are not read again if
  they were published before that search. Keep the limits high for real runs; lower them only for tests.
- The timeouts apply to the next start of the services: recreate them after editing `.env`
  (`docker compose -f infra/docker-compose.yml up -d`).
