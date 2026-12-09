# ADR 0028 – Pilot sources: Zadig, ARS Toscana and AIPO

Status: accepted (DEV only). Completes T12 with three sources.

## Decision

- Three open-access sources are registered by `infra/scripts/seed.sh` through the API (so each change is
  audited): AIPO Rassegna (`ojs`, ADR 0011), Pharmaco Vigilance by Zadig (`zadig`, news) and ARS Toscana
  documents (`ars_toscana`, bulletin). New source types `press_release` and `news` join `journal`, `bulletin`
  and `congress_proceedings`.
- **Authorization:** the requester stated that the terms of use of these sources are guaranteed
  to be approved (2026-12-08). This was **not verified by the team**: the ARS pages say "Tutti i diritti riservati" and
  Zadig shows "© Zadig" without a licence. Only publicly readable pages are fetched, at the polite rate of
  ADR 0007 (Zadig's `robots.txt` sets a 10 s crawl delay, honoured by the scraper).
- Example products for the demo: amiodarone, sotalol, prednisone. The real list is kept in Settings.

## How the adapters read the pages (standard library only, shared helper `_html.py`)

| Source | Platform | List | Item |
|---|---|---|---|
| `zadig` | Drupal 7 | `/frontpage` and `?page=N` (links `/node/<id>`) | title, date in the "submitted" line, short description; no PDF |
| `ars_toscana` | Joomla | `documenti.html` and `?start=N` (links `/<id>-<slug>.html`) | `h1`, "Data pubblicazione", PDF link |
| `ojs` | OJS 3.1 | archive | unchanged |

Pages are numbered newest first, so the search stops after the usual number of pages outside the window.
Checked on the real pages on 2026-12-09 (list and one item per source); tests use invented fixtures.

## Limits

- Zadig items hold a summary, not the study: the extracted text is short. ARS reports are long PDFs.
- No selectors beyond what was seen; a redesign breaks the adapter, and the source then fails visibly
  (`source.consulted` with errors).
