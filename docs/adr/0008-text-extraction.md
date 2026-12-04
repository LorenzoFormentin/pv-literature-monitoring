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
  with the reason; the article status follows. Actor `agent` within a search run, else `system`.
- **OCR settings:** Docling defaults.

## Measurements (macOS, throwaway stack)

| Document | Result | Time |
|---|---|---|
| Native PDF, 3 pages (English) | 37 blocks | 4 s |
| Same, rendered to images | 37 blocks | 13 s |
| HTML article page | 6 blocks | under 1 s |

Italian, synthetic one-page images (Arial, Times New Roman): default settings reach 0.999 similarity with all
accented letters; EasyOCR 0.94-0.97 with words out of order; Tesseract in this image fails for Italian (only the
English data is installed), which matters if plan B is ever needed.

## Limits

- Not tested on real Italian scans (noise, skew, columns).
- A new extraction replaces the file; keep versions once case fields point to its passages (T16).
- HTML Markdown still contains menus and page chrome.
- Nothing calls the job automatically yet (T14).
