# ADR 0015 – case_extraction: configurable fields, cases with passages, seriousness and priority

> Seriousness values and the priority were replaced by [ADR 0027](0027-seriousness-and-priority.md).

- Status: accepted, **provisional**; **not verified against Azure** (no model has ever been called)
- Date: 2026-12-06
- Ticket: T16

## Context

`case_extraction` (plan §6, node 7) follows `llm_screening`, for articles judged `screened_in`. It creates the possible
adverse cases of the article: the value of each field with the passage it comes from, the seriousness the article
reports, and a priority from rules. The case fields, the priority rules and how to count cases are **not defined**
(plan §12): everything here is a placeholder. Deduplication belongs to T20–T22: a case is always
`possible_adverse_case` and `to_be_reviewed`.

## Decisions

| # | Decision | Why | To change or undo it |
|---|---|---|---|
| 1 | **The table `case_schema` is the source of the fields.** Migration `0010` seeds the 16 starting fields, taken from the Figma and `frontend/src/mocks/caseSchema.ts`, **all marked `TODO(info-mancante)`**: Age, Sex; Active substance, Route, Dose, Frequency, Indication, Duration; Reported term, MedDRA preferred term, Onset, Outcome; Seriousness, Criterion; Reporter, Country. The article fields (title, authors, ...) are columns of `articles`, not here. A definition has label, section, order, type `text`, `active`, `todo`, and optionally `derived_from` and `values`. | The table already existed (plan §7.1); a screen to edit it can come later without a new model. | Files plus a synchronisation into the table (alternative B of the plan review): more moving parts, changes reviewed as pull requests. |
| 2 | **The version of the schema is a hash of the active definitions** (`case_schema#<hash>`), recorded in the audit trail. A field no longer wanted gets `active: false`: cases already refer to it. | It changes by itself with any edit, even one made in SQL. | `agent/case_schema.py`. |
| 3 | **Seriousness and criterion: source of truth.** They are schema fields **and** columns of `cases` (`seriousness`, `seriousness_criterion`), filled together at creation. **When the operator corrects them the source of truth is `case_fields`** (`operator_value` if set, else `ai_value`); the columns are **copies kept for filters and lists**. **T24 must update field and column in the same transaction**, accept only `serious` / `non_serious` for the column (it has a check constraint), and decide whether the priority is recalculated. | Two places can disagree; one has to win. | Drop the columns and filter on the fields (needs an index on the value). |
| 4 | **MedDRA preferred term is a proposal of the model.** It is not written in the article, so it has no passage of its own: the schema says `derived_from: reported_term`, the model gives no passage for it, and the code stores **the passages of the reported term**. It is only valid with a reported term. No MedDRA dictionary is used: the term is **not checked** and the operator must confirm it. | "A value always has a passage" would otherwise make every answer invalid. | Remove the field (`active: false`), or code it against a dictionary in a later ticket. |
| 5 | **One call per article**, which returns a list of cases, **with no cap**. **One case per patient described individually**, even without a name ("a 67-year-old woman"); figures that concern a group only create none. | One call is cheaper and keeps the count consistent. The Figma says "an identifiable patient, a monitored active substance and an adverse event". | `agent/prompts/case_extraction/v1.md` and `find_problem`. How to count case series, several events, several suspect substances: `TODO(info-mancante)`. |
| 6 | **Output** (`ExtractionOutput`, Pydantic, strict): for each case, one entry per active field: `key`, `value` (text or `null`), `passages` (block numbers). The keys must be exactly the active ones, each once. A field the article does not report is `null`: **never guessed**. Values are text as the article writes it, **without normalisation**. A row of `case_fields` exists for every active field, empty ones included. | Traceable and complete forms for the draft (T18). | `agent/case_extraction.py`. |
| 7 | **A value always has a passage.** The code resolves page and position from the extraction and drops block numbers that do not exist. A value left with no valid passage, a value outside `values`, a proposal without its source, wrong keys: **`invalid_output`**, no case is created. | A hallucinated reference must not pass. | Accept the other fields and empty only the bad one: a later decision, see "Open points". |
| 8 | **Passages keep the text of the block** (`block_index`, `text`, `locations`). | A case stays readable if the text of the article is extracted again (the old `shortcut` of ADR 0008). | Store the block number only and version the extractions. |
| 9 | **Priority from rules in `agent/priority_rules/v<N>.json`**, active number in `app_settings.priority_rules_version` (default 1), recorded version `v<N>#<hash>`. **Placeholder (`TODO(info-mancante)`):** `serious` → `high`, `non_serious` → `low`, not stated → `medium`. | Plan §7.1: based mainly on seriousness; the values are not decided by the PV team. | A new `v2.json` and the number in `app_settings`. |
| 10 | **`day_zero` is the date, in UTC, of `articles.discovered_at`**, the same for all cases of the article. | Plan §6: day zero is the date of discovery. | `_record_cases`. See "Open points". |
| 11 | **Outcome → state of the article.** Success with at least one case → `cases_created`; success with none → **`no_case_found`** (a result, visible, not a discard); any other outcome or `too_long` → **`extraction_failed`**: not extracted, taken again by the next search. Cases, fields and state are written **in one transaction**, so a retry never duplicates a case. | A failed call is not an answer (ADR 0012). | `extract_cases`. |
| 12 | **Audit: two new actions**, `article.extracted` (versions and number of cases) and `article.extraction_failed` (reason and versions); `case.created` is the existing one, once per case, with versions, counts of fields and proposals, **seriousness and priority class**. **Never the values of the fields, nor the text of the criterion**: they can hold patient data and the trail cannot be erased. | Closed catalogue (ADR 0003); data protection. | `app/audit.py`. |
| 13 | **`EXTRACTION_ENABLED`, default `false`**, and the extraction runs only if **`SCREENING_ENABLED` is also true**. | Article text goes to the model only after the data processing agreement and an EU region are confirmed (ADR 0014); the separate flag keeps cases from being created with placeholder fields. | Set it to `true` once the team has defined the fields and the rules. |
| 14 | The search summary adds `extraction_enabled`, `awaiting_extraction` (articles `screened_in`), `cases_created`, `no_case_found` and `extraction_failed`. `screened_in` is no longer final and is not counted in `not_judged`. | With the flag off the search must not look complete. | `finish_search`. |
| 15 | A search does not start if the schema, the rules or the prompt cannot be read (run `failed`, reason recorded). | One clear error instead of one per article. | `check_ready`. |
| 16 | Time limits **unchanged**: two calls per article are 2 × 16 minutes at worst, inside the 6 h soft limit of `article.process`. | The extraction runs in the same task. | `app/worker.py`. |

## Open points

- **`day_zero`:** the UTC date can differ by one day from the local date for a discovery shortly after local midnight
  (in a time zone ahead of UTC). **To decide with the PV team and the QPPV** whether day zero counts the discovery
  or the publication, and in which time zone.
- **How to count cases:** case series, several events or several suspect substances for the same patient
  (`TODO(info-mancante)`).
- **Zero cases after a positive screening** is `no_case_found`: visible only in the counts and the audit trail, because
  T17 lists cases. To decide with the team whether and where to show these articles.
- **One bad field fails the whole article**, which is sent again at every search with no cap, like in ADR 0014. A
  large series can end as `incomplete` every time.
- The fields, the priority rules, the seriousness criteria (free text, no closed list) and the MedDRA coding are
  placeholders.
- Patient data are now stored in the database (`case_fields`), not in the audit trail: retention and erasure are
  undefined (plan §12).
- Not verified: any model call, the strict schema with nullable values on Azure, the size of the answers.

## Verified (2026-12-06, Windows)

- Backend tests on PostgreSQL with the model simulated (no network): cases, passages, proposals, priority, every
  outcome, `too_long`, seven kinds of untrustworthy answers, the stages off, a field switched off, unusable schema, and
  that no value reaches the audit trail.
- Throwaway container stack: migration `0010` (16 fields, all with the `TODO`); flags off: article `selected`; flags on
  without Azure values: `screening_failed`, no case.
- Worker memory (limit 512 MiB): 186–240 MiB of anonymous memory at rest; **peak 317–389 MiB** in repeated starts and
  searches, **and one peak of 496 MiB** in a first measurement (not explained, no out-of-memory kill). The margin is
  thin: look at it before raising the load, and do not raise the limit without asking.

**Not verified:** any call to Azure, macOS, arm64 images.
