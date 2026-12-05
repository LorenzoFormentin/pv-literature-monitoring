# ADR 0011 – First pilot source

- Status: accepted; the decisions are **provisional** until the terms of use are confirmed and T14 has run on the source
- Date: 2026-12-05
- Ticket: T08b

## Decisions

| # | Decision | Why | To change or undo it |
|---|---|---|---|
| 1 | Pilot source 1 is **Rassegna di Patologia dell'Apparato Respiratorio** (AIPO), `https://www.aiporassegna.it/issue/archive`. It is the only one for now. | Of the sources evaluated, AIPO is the only one with a declared licence (CC BY-NC-ND 4.0), a permissive `robots.txt` (only `/cache/`) and a platform already covered by the `ojs` adapter. | Register another source in Settings; add an adapter only if it needs one. Sources cannot be deleted, only left inactive. |
| 2 | It uses the **`ojs` adapter**; there is no `aipo` adapter. | No difference found on its pages that needs one. | Add `scraper/adapters/aipo.py` extending `OjsAdapter`, register it in `ADAPTERS`, change the source's adapter in Settings. |
| 3 | **Language** is stored as the site declares it: no filter, no new column. It is **unreliable** (`it` on an article written in English): **T14 and T15 must not use it to decide anything.** | The model is multilingual and Docling supports Italian (plan 4.1). | Detect the language from the extracted text, in a later ticket. |
| 4 | **PDF is the primary source of the text** for T14; the HTML page is the fallback. The pipeline is unchanged. | The plan (6, 9.2) needs page and position, and HTML has no pages (ADR 0008). | T14 chooses which `kind` to download. |
| 5 | A year is **never completed into a date**: `publication_date` only when complete. `DC.Date.issued` is not used; the visible text is not read. | See "Dates" below. | Read another field in `OjsAdapter.parse_article`; T14 decides first which date it needs. |
| 6 | **Only the first archive page** is read. | It lists 35 issues, 2018 to 2025, far more than 12 months. | Follow `/issue/archive/<n>` in `parse_toc` (see the `shortcut:` comment there). |
| 7 | Repeated **spaces are collapsed** in OJS metadata. | Clean titles and author names (deduplication already normalizes titles, plan 8.1). | Revert the commit "collapse repeated spaces". |
| 8 | The source is registered by hand (`infra/README.md`), **inactive**; no seed. | A person confirms the terms of use first. | Activate it in Settings after the confirmation. |
| 9 | **T12 is deferred** until there are more pilot sources; it does not block T14, which depends on T07, T09 and T13. The plan document is not changed. | Only one pilot source is known. | Start T12 when other sources are given. |

**Terms of use: not confirmed.** The article pages declare CC BY-NC-ND 4.0 and the site says open access. Nobody has
yet confirmed that this allows our use.

## Candidates considered (preliminary)

Dated 2026-12-05. This comes from a **cursory check** and must be verified again when T12 restarts.

- **ARS Toscana**, `https://www.ars.toscana.it/pubblicazioni-ns/documenti.html`
  - Joomla; list paged with `?start=N` (20 entries per page); each entry leads to a PDF.
  - Technical reports (for example "Rapporto sui farmaci in Toscana"), not articles with cases.
  - "Tutti i diritti riservati" (all rights reserved). The legal notes ("Note legali") forbid reproduction unless
    expressly permitted and allow only personal non-profit use; they say nothing about scraping.
  - `robots.txt` has two `User-agent: *` groups.
  - **Excluded from T12** until there is a written authorization and a decision on relevance. The current source type
    values have no "report" type.
- **Zadig** (Focus Farmacovigilanza)
  - Link given: `https://www.pharmaco-vigilance.eu` (English edition, partial translation). The Italian edition,
    `https://www.farmacovigilanza.eu`, is preferred for the Italian affiliate and to avoid duplicates.
  - Drupal 7, HTML only, no PDF.
  - Section `/news`: summaries of studies, `?page=N`, about 112 pages; full text of about 450 words read without
    signing in. The case reports (`/elenco-case`) stop at 2024.
  - The DOI in the text is the one of the summarized study, not of the item.
  - "© Zadig", no licence and no terms of use: a **written authorization is needed before activating it**.
  - `robots.txt` of the English host: crawl delay 10 s. The one of the Italian host was not checked.

## How the adapter reads the source

Plan 4.2, with the existing `ojs` rules (no CSS selectors, nothing specific to this journal):

| What | Rule | On this source |
|---|---|---|
| Archive | the access link of the source | `/issue/archive`, redirected to `/issue/archivio` |
| Issues | links of the page whose path ends in `/issue/view/<id>` | the PDF of a whole issue (`/issue/view/<id>/<file>`) is not taken |
| Articles | links of an issue page whose path ends in `/article/view/<id>` | |
| Metadata | `citation_*` meta tags of the article page; no `citation_title` means not an article | |
| PDF | `citation_pdf_url` | `/article/download/<id>/<file>` |
| HTML | the article page itself | it holds the full text |

Only the host of the access link is visited (keep `www.`). `robots.txt` sets no crawl delay, so the 2 s pause of
ADR 0007 applies. The folder name under `storage/raw/` is given by the caller of `/download` and is not decided yet
(T14); the chain check used `aiporassegna`.

## What was observed (2026-12-05)

Pages read through the scraper's limits: archive (both pages), the latest issue (V. 40, issue 4, 9 articles), articles
814, 825 and 842, and the PDF of article 825.

- **Platform:** Open Journal Systems 3.1.2.4 with a custom theme. `robots.txt` only excludes `/cache/`.
- **Archive:** `/issue/archive` redirects to `/issue/archivio` on the same host. Issues are plain `<a href>` links
  under year headings, with no drop-down in the HTML. Two pages: 35 and 25 issue links.
- **Metadata:** title, authors, journal, ISSN, year, volume, `citation_language`, `citation_pdf_url`. **No** DOI, page
  numbers or issue number.
- **Formats:** the only galley is a PDF; the full text is also in the article page.
- **Article language:** mainly Italian, some English. Judging by the titles, V. 40 issue 4 has 7 articles in Italian
  and 2 in English; the three articles opened all declare `it`.

### Dates

| Where | Value on the articles read |
|---|---|
| Issue title | "Dicembre 2025" |
| `citation_date` | `2025` |
| Visible "Pubblicato" | `2026-07-30` (also `DC.Date.created`) |
| `DC.Date.issued` | `2026-07-31` |

So `publication_year` is 2025 and `publication_date` is empty, while the article went online in July 2026. The
12-month window of T14 has to choose which date to use (publication, online, or `discovered_at`).

### Loading the same page twice

The second load of article 825 gave **409** (`already exists with different content`): the HTML differed only in the
CSRF token and in the height of the cookie banner. The cleaned Markdown was **identical**. For T14, and for any
HTML-only source: compare the hash of the Markdown, or treat the 409 as "already saved". The Markdown includes view and
download counters, which did not change between the two loads but are expected to change over time, so its hash may
not stay stable either. The PDF was downloaded once; whether its bytes are stable was not tested.

### Chain check (scraper → `/download` → extraction)

Throwaway stack and storage, article 825, no change to the code:

| Original | Result |
|---|---|
| PDF, 969 kB | 9 pages, 145 blocks, 5,324 words, every block with page and position |
| HTML page | 10 blocks, 5,302 words, one block of 17,599 characters; cookie banner and menus kept |

The HTML result confirms decision 4: its positions are too coarse to point at a passage.

On Windows 11 (Docker Desktop, WSL2) the extraction took about 15 s for the PDF and under 1 s for the HTML page.

## Limits

- One source, one issue and three articles read; older issues may use another markup.
- Only article 825 went through download and extraction; the text was spot-checked, not compared line by line.
- No golden set yet; one OJS source does not show how other platforms behave.
- Scraper memory was not measured on this source (ADR 0007 has the figures on the test journal), and nothing was run on
  macOS.

## After T14

How T14 chose the date, the document to download and what to do with a changed page: ADR 0013 and ADR 0007. T14 made
no request to this source.
