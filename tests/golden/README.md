# Golden set

A golden set is a group of articles from the pilot sources that the operators annotate by hand. Plan §11 says what
each annotation holds: whether the article is relevant, its cases, the value of each case field, and known
duplicates. The set is used to measure the system and, in T28b, to calibrate the deduplication. Decisions and
reasons are in ADR 0030.

## What is in this folder

Only **synthetic** sets: invented articles marked `"synthetic": true`.

- `synthetic/golden.json` is the synthetic golden set: nine invented articles about an invented product.
- `synthetic/simulated_answers.json` holds what the simulated model answers for each of them.

The answers contain deliberate errors, so the metrics are not trivial. Results measured on this set are a
**synthetic baseline**: they test the measuring and say nothing about the real model.

**Real golden sets never go in this folder or anywhere in git.** They refer to real articles and contain patient
data. They live only in `STORAGE_PATH/golden/` on the machine that ran the search, and a test fails if a
non-synthetic set is committed here.

TODO(info-mancante): how the operators exchange a local golden set.

## Format `golden-set/v1`

The model and the validator are in `backend/evaluation/golden.py`.

| Field | Meaning |
|---|---|
| `format` | always `golden-set/v1` |
| `synthetic` | `true` only for invented sets |
| `case_schema_version` | the `case_schema` version the cases were annotated with |
| `articles[].key` | short neutral key, e.g. `A001` |
| `articles[].article_id`, `source_url`, `original_sha256`, `text_sha256` | real sets only: the reference into the local database and storage, and the hashes of what was annotated |
| `articles[].title`, `text` | synthetic sets only: the invented article |
| `articles[].relevant` | the article reports at least one possible adverse case for a monitored product |
| `articles[].safety_information` | safety news that is not a patient case (ADR 0029) |
| `articles[].cases[]` | `key` and `fields` (field key → value, `null` when the article does not report it) |
| `articles[].annotator`, `annotated_on`, `notes` | who annotated and when |
| `duplicates[]` | `level` (`article` or `case`), `first`, `second`: keys of two items the operators know are the same |

A real set holds references and hashes, never text. If an original or an extracted text changes after the
annotation, `sheets check` reports the item, and it is left out of the measures until it is annotated again.

## How the operators annotate

The work steps:

1. Someone with access to the local stack runs `python -m evaluation.sheets select --runs <ids>`. The command is
   in `infra/README.md`. It writes a folder under `STORAGE_PATH/golden/` with `articles.csv`, `cases.csv`,
   `duplicates.csv` and `manifest.json`.
2. Open the CSV files with Excel or LibreOffice set to Italian. They use `;` as separator and UTF-8 with BOM.
   - **Save them as "CSV UTF-8"**, with `;` or `,` as separator.
   - **Do not edit** `key`, `article_id` or `manifest.json`.
3. **`articles.csv`**: one row per article. Open the article from `url` and read it whole. Then fill in:
   - `relevant`: `yes` if it reports at least one possible adverse case for a monitored product, otherwise `no`.
   - `safety_information`: `yes` if it is safety news that is not a patient case. If empty, it counts as `no`.
   - `cases`: how many cases you wrote in `cases.csv` for this article.
   - `annotator`, `annotated_on` (`YYYY-MM-DD`; the format Excel shows, `DD/MM/YYYY`, is accepted too) and `notes`.
4. **`cases.csv`**: one row per case (patient) of a relevant article.
   - `article_key` is the article's key, and `case_key` is a new key such as `A001-C1`.
   - Write each value as the article states it. Leave the cell empty when the article does not report it.
   - The fields are the active `case_schema` fields, which are placeholders today (`TODO(info-mancante)`).
5. **`duplicates.csv`**: one row per pair you know is the same:
   - `article` with two article keys, when the same article was published twice;
   - `case` with two case keys, when the same patient is reported in two articles.
6. Run `python -m evaluation.sheets import <folder>`. It lists every mistake by file and row. Once there are none,
   it writes `golden.json` next to the sheets.

The sheets show nothing of what the system decided, so the annotation is blind. Use the article, not the app.

TODO(info-mancante): who annotates, whether a second operator reviews, and how many articles.
