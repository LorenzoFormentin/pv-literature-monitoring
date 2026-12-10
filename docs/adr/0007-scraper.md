# ADR 0007 – Scraper service and adapter interface

- Status: accepted
- Date: 2026-12-03
- Ticket: T08 (pilot source still open)
- Update 2026-12-05 (T08b): the first pilot source is chosen and uses the `ojs` adapter, see ADR 0011. The statements
  below about a missing pilot source describe the state at T08. Its terms of use are still not confirmed.

## Decisions

- **Image:** built on `unclecode/crawl4ai:0.9.6`; our FastAPI service replaces its own server. The versions of
  FastAPI, uvicorn and httpx are pinned to the image's ones; `crawl4ai` itself is not in `uv.lock` (CI tests need no
  browser).
- **Adapters only parse HTML** (`parse_toc`, `parse_article`); fetching, politeness and storage are shared.
- **Pages** are loaded with Crawl4AI; **PDF files** with httpx, checking every redirect.
- **Boundaries:** http(s), the host of the configured source only, public IP addresses only, robots.txt (including
  `Crawl-delay`), one request at a time per host with at least 1 s between them (changed from 2 s and made configurable, ADR 0030), 50 MB per file, user agent
  `LiteratureMonitoring/0.1 (DEV prototype)`.
- **Originals** go to `storage/raw/<source>/<year>/<article_id>.(pdf|html)` and are never overwritten with
  different content.
- **Provenance (T14, 2026-12-05):** `<article_id>.<kind>.url` next to the original holds the requested URL. A later
  download from the same URL answers `already_saved` with the stored file and hash, whatever the new bytes are; different
  content from another URL, or a file of unknown origin, is 409. Why: web pages change at every load (CSRF token, ADR
  0011), and accepting any existing file could give an article the document of another, e.g. after a database reset that
  keeps the storage. The worker uses `storage/raw/source-<id>/`.
- **No database access:** responses say what was consulted; the worker writes the audit events (T14).
- **`ojs` adapter:** generic for Open Journal Systems (`citation_*` meta tags), written to exercise the interface.
  It is not a confirmed pilot source and no journal URL is configured.

## Measurements (macOS Apple Silicon)

Test on the open-access Annali dell'Istituto Superiore di Sanita (OJS 3.3, robots.txt only excludes `/cache/`):
current issue (15 articles), archive (51 issue links), one article's metadata, its PDF (315 kB) and HTML page, each
call 1-3 s. Memory: 50 MiB idle, 646 MiB after the run, peak 974 MiB; limit **2g**, `shm_size` 1g.

## Limits

- The browser follows redirects itself: the final host is checked and the content discarded, but the request has
  already been made. Addresses are checked before connecting, not pinned (DNS rebinding).
- Browser sub-resources (scripts, images) are not restricted to the source host.
- robots.txt is cached until the service restarts.
- Site metadata may disagree with the document: on the tested article the page declared pages 293-294, the PDF header 296-298.
- Terms of use of each real source must be checked before adding it (TODO(info-mancante): pilot sources).
