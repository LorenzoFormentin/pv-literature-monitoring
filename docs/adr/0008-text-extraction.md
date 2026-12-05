# ADR 0008 – Text extraction

- Status: accepted
- Date: 2026-12-04
- Ticket: T09

## Decisions

- **`OcrClient`** (`app/ocr.py`) with a Docling implementation on the asynchronous API. Plan B is not implemented.
- **Output** `storage/extracted/<article_id>.json`: engine, pages with size, blocks in reading order. Each block
  has an index, a label, the text and its locations (page and box in PDF points from the top-left corner).
  Running headers and footers are left out; tables become one line per row.
- **HTML:** the scraper stores its Markdown next to the original (`.md`); one block per paragraph, the index is the
  position.
- **Job** `article.extract_text` in the worker (concurrency 1: one document at a time for docling). No transaction
  stays open during OCR.
- **Integrity:** the original must be under `storage/raw` and match the recorded SHA-256. A partial conversion or an
  empty result is a failure.
- **Audit:** `article.text_extracted` with hashes and duration, or `article.text_extraction_failed` (new action)
  with the reason; the article status follows. Actor `agent` within a search run, else `system`. Any error is
  recorded. `input_hash` is the hash of the file the text was read from: the PDF, or the Markdown for HTML (the
  hash of the HTML original is in `articles.sha256`). The scraper writes both files all or nothing.
- **Time limit:** the extraction task has a soft limit of 6 hours (recorded as a failure) and a hard limit 5
  minutes later; the other tasks keep the 1 hour hard limit.
- **OCR settings:** default engine and language settings, no picture images.
- **Light OCR:** docling's memory grows with the pages of one conversion, so the client sends 5 pages at a time and
  joins the results. The service runs one engine with shared models, one page per batch and `MALLOC_ARENA_MAX=2`;
  limit **3g** (was 4g), `restart: unless-stopped`.
- **HTML cleaning** (`scraper/clean.py`, Crawl4AI options): `nav`, `footer`, `aside` and landmark roles are removed,
  links and images dropped, and the `main` element is used when it holds at least half of the cleaned text. `form`
  and `header` are kept on purpose. The stored original HTML is untouched.

## Measurements (macOS, throwaway stack)

| Document | Result | Time |
|---|---|---|
| Native PDF, 3 pages (English) | 37 blocks | 4 s |
| Same, rendered to images | 37 blocks | 13 s |
| HTML article page | 6 blocks | under 1 s |

Italian, synthetic one-page images (Arial, Times New Roman): default settings reach 0.999 similarity with all
accented letters; EasyOCR 0.94-0.97 with words out of order; Tesseract in this image fails for Italian (only the
English data is installed), which matters if plan B is ever needed.

## Verification on a long document (macOS)

ARS Toscana, "Rapporto sui farmaci 2026", 187 pages, 4 MB, Italian, downloaded by the scraper.

| Conversion | Limit | Peak memory | Time |
|---|---|---|---|
| whole file, previous settings | 4g | reached the limit (4.0 GiB) | 231 s |
| 10 pages at a time, light settings (benchmark) | 3g | 2.4 GiB process memory, 2.5 GiB with cache | 257 s |
| 5 pages at a time, through the worker (final) | 3g | cache included, reached the limit; no OOM, no restart | 289 s |

The chunked result has the same 65,063 words as the whole-file one (187 pages, 3,855 blocks). 99.5% of the long
lines of the PDF text layer are found as they are; the rest are mostly table rows laid out differently. A 45-page
scan peaked at 2.8 GiB process memory with 5 pages at a time.

Web pages: on the ARS publication page the Markdown went from 12.5k to 7.2k characters with the long paragraphs of
`main` kept; on the Annali article page from 5.1k to 0.9k.

## Limits

- **Tables with rotated or merged headers lose their structure** (seen on page 47: all column names in one cell).
  Values are present but the column they belong to is ambiguous; relevant for T16.
- A paragraph that crosses a range of 5 pages is split into two blocks.
- Scans longer than 45 pages have not been run to the end under 3g.
- Lists of related items inside `main` survive the cleaning; a pilot source adapter can narrow the content (T08b).
  Update 2026-12-05: T08b added no narrowing; on the pilot source the PDF is the primary text (ADR 0011).

- Not tested on real Italian scans (noise, skew, columns).
- A new extraction replaces the file; keep versions once case fields point to its passages (T16).
- Nothing calls the job automatically yet (T14). Since T14 the search calls it for every article (ADR 0013).
