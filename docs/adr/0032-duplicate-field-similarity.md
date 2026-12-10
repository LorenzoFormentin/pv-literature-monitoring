# ADR 0032 – "Similarity" column in the Duplicates list (T32)

Status: accepted (DEV only). Requester's decisions of 2026-12-10, a request outside plan §10.

The ticket number is T32 because T31 is used by the open PR #33 (crawler limits). That PR also adds an
`0030-…` ADR, which collides with ADR 0030 of T28 and must be renumbered before it is merged.

## Decision

- **What the column shows.** The Duplicates list gains a "Similarity" column after Evidence. For a case pair it
  shows how similar the two cases are, with **equal weight for every active `case_schema` field**: the fields
  extracted by `case_extraction`, derived proposals included.
- **It is information for the operator only.** Detection, evidence, the weighted score, thresholds, weights,
  policy, decisions, case states and the audit trail are unchanged (plan §8.2). Tests check this.
- **Calculation (method A).** In `agent/case_similarity.py: field_similarities`:
  - one cosine per field that has a value in both cases;
  - fields empty on either side are left out (plan §8.2);
  - the result is the simple mean of the cosines.
- **How values are compared:**
  - Texts are compared after collapsing whitespace.
  - A list value (such as `active_substance`) becomes one text, sorted.
  - Identical texts count 1 without a call.
  - Negative cosines count 0, as in `positive-cosine-v1` of T22.
- **Value of a field.** The effective value from the existing `app/field_values.py: effective_value`: the
  operator's correction if there is one, otherwise the AI value.
- **When it is computed.** Once, when the pair is created, in the same pass as the T22 detection
  (`agent/case_dedup.py: process_comparison`).
  - The values are read in a short session and the embeddings are requested after `compare_cases`, **before**
    the write transaction. No lock is held during the network call.
  - All texts of the new pairs go in **one** `EmbeddingProvider.embed` call, deduplicated. The adapter sends
    them 16 per request.
  - `persist` writes the result only when it inserts the pair.
- **No recomputation.** A pair that already exists keeps its first value, even if found again or created
  concurrently: the insert is `ON CONFLICT DO NOTHING` (tested with two concurrent sessions).
  - **Detection-time data:** the similarity reflects the data when the pair was detected. It is **not updated**
    by later corrections of the operator.
- **Storage.** Three nullable columns on `case_duplicate_candidates` (migration 0021): `field_similarity`,
  `fields_compared` and `fields_total`, with a check constraint.
  - No new table, job, flag, audit action, fingerprint or model profile.
  - No backfill: it is derived data, not a decision.
- **The four states of the cell** (`frontend/src/lib/duplicateSimilarity.ts`, tested):

  | State | Columns | Cell |
  |---|---|---|
  | Computed | all three set | `0.874 · 9/16 fields` |
  | No field filled in both cases | `fields_compared` = 0 | `No fields to compare` |
  | The embeddings service failed | `fields_compared` null, `fields_total` set | `Not computed` (never 0) |
  | Pair detected before T32, or an article pair | all three null | `—` |

- **Gating.** It runs only where T22 detection runs: under the existing `INDEXING_ENABLED`, with an active case
  policy, through the Azure embeddings adapter (ADR 0012, 0019). A separate flag was not needed: the
  computation has no other trigger.
- **No patient data in logs or errors.** The function does not log, and a failure reason never contains a
  value (tested).
- **Figma.** The design (screen 08) shows Similarity as High/Medium/Low badges, with a filter and sorting. The
  list shows a number with the count of fields instead, and has no filter or sorting: the High/Medium/Low
  thresholds are not defined (`TODO(info-mancante)`), and the list sorts by no column today.

## Limits

- **Short texts.** Embeddings of very short texts discriminate poorly. "male" and "female", or "40 years" and
  "67 years", can have a high cosine. The value is an aid to reading, not a measure of identity; equal weight
  makes such short fields count as much as the event.
- **More case data goes to Azure.** With this column, up to **16 case fields** go to the embeddings service,
  no longer only the 4 of the T20 case document (ADR 0019).
  - **Check with the requester** that the data processing agreement covers this.
  - Patient data retention remains open (plan 12).
- **Today the column is empty in DEV.** Case pairs exist only with an active case policy, which is inactive
  until T28b (ADR 0021).
- **Network time.** A comparison that creates many pairs makes one embeddings call, inside the time limits of
  the case comparison task. A failure leaves every new pair of that pass "Not computed".

## To change or undo it

- **Recompute after corrections.** That would need a new decision: a recomputation job and a version of the
  calculation.
- **Use another method** (one cosine on a concatenated text, or weights): change `field_similarities` and
  record a version. Values already stored keep the old meaning.
- **Remove the column.** Drop it from `DuplicatesPage.tsx` and `PairRow`. Then call `field_similarities` no
  longer in `process_comparison`. Finally, add a migration that drops the three columns (never edit 0021).

**2026-12-10 (T34, ADR 0034):** the list and the comparison now show the value as a percentage, or "Not computed"; the
"9/16 fields" detail and the separate "No fields to compare" wording are no longer shown. Storage is unchanged.
