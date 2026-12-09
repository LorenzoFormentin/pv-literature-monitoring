# ADR 0027 – Seriousness levels and computed priority

Status: DEV decision of the requester (2026-12-09), subject to change. Replaces ADR 0015 decisions 3 and 9
for the values and the priority; the rest of ADR 0015 stands.

## Decisions

| # | Decision | Why |
|---|---|---|
| 1 | **Three seriousness levels:** `fatal_life_threatening` (death or risk of death), `other_serious` (hospitalisation or risk of it, or permanent disability), `not_serious` (neither). Shown as "Fatal/Life Threatening", "Other Seriousness", "Not Serious". | Given by the requester. They replace `serious` / `non_serious`. |
| 2 | **The model always decides the seriousness** from the adverse event of each case. It is never empty: an answer with no seriousness is `invalid_output` and the article is tried again. The text of the article does not have to say it. | The requester: the level follows the event; with no worse consequence it is `not_serious`. |
| 3 | **`seriousness` and `seriousness_criterion` are proposals** derived from `reported_term` (like the MedDRA term): no passage of their own, they rest on the passages of the reported term. The criterion says in a few words why. | The level is a classification, often not written in a sentence. The prompt `case_extraction/v2` holds the three definitions. |
| 4 | **Priority = 0.6 × min(days since day zero, 15) / 15 + 0.4 × seriousness weight**, weights 1, 0.5, 0 (fatal, other, not serious; **not stated counts 0.5**). **High from 0.66, Medium from 0.33, else Low.** The older and the more serious a case, the higher. | Weights and the 15 day cap are given by the requester. The thresholds and the weight 0.5 for "not stated" were proposed and approved. |
| 5 | **Computed on every read, never stored.** One rule in `agent/priority_registry.py`: a Python form (detail, draft) and the same as a SQL expression (filters, sorting, duplicate queue); a test checks they agree. `cases.priority` stays as an unused legacy column. | "Recalculated at every view". A stored value would age wrong. |
| 6 | **Only open cases have a priority** (`to_be_reviewed`, `in_progress`). Approved, rejected and excluded cases show none. The filter value `not_stated` now means "no priority". | A closed case needs no ordering, and its age would make it look urgent. |
| 7 | **Rules file `priority_rules/v2.json`** (weights, cap, thresholds); `v1.json` is removed. Day zero is the UTC date (ADR 0015) and "today" is the UTC date. | A released file is not edited, so a new version; v1 has another format. |
| 8 | **Migration 0019** maps the stored values (`serious`→`other_serious`, `non_serious`→`not_serious`) in `cases` and `case_fields`, changes the constraint and the two schema definitions. Saved clinical sheets (`case_revisions`, append-only) keep the old words: only synthetic data existed. | |

## Consequences and limits

- A fatal case that has just arrived is **Medium** (0.4); it becomes High after 7 days. A not serious case reaches
  Medium after 9 days. This follows from the weights and is open to change (the requester).
- Sorting and filtering by priority run the formula in SQL for every row; fine for DEV volumes.
- Not checked against real articles: no model was called.
