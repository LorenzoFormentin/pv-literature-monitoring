# ADR 0030 – Golden set, end-to-end test, metrics and calibration tools (T28)

Status: accepted (DEV only). Requester's decisions of 2026-12-10. The calibration itself is **T28b**.

## Context

Plan §11 asks for a golden set of articles from the pilot sources, annotated by the operators (relevant yes/no,
cases, field values, known duplicates). It also asks for four metrics (screening, fields, deduplication, time and
cost per article), an end-to-end test on a small set and prompt regression. T21 and T22 left the dedup thresholds
and weights to be calibrated on that set (ADR 0020, 0021).

The requester stated these premises for T28. None of them was verified by the agent:

- the terms of use of AIPO and the T12 sources are confirmed in writing;
- the data processing agreement and an EU region are confirmed;
- the Azure credentials are only in the local `infra/.env`.

**No annotated golden set exists yet.**

## Decisions

### Format

- **Format `golden-set/v1`**, in `backend/evaluation/golden.py` (Pydantic model and validator) and described in
  `tests/golden/README.md`.
- **Contents of a set.** It holds articles (key, annotation, cases with one value per field key) and known duplicate
  pairs, either of articles or of cases.
- **What the validator refuses:**
  - repeated keys;
  - cases with different field keys;
  - cases on an article not marked relevant;
  - pairs that point to unknown or identical items.

### Real data stays local

- **No text in a real set.** A real set holds only references and hashes: the article id in the local database,
  the source URL, the SHA-256 of the original and the SHA-256 of `extracted/<id>.json`. The validator refuses
  title or text in a real set.
- **Only synthetic text in git.** Only a set marked `synthetic: true` may carry invented text. A test checks that
  every set in the repository is synthetic.
- **Where real sets live.** Real sets live only under `STORAGE_PATH/golden/` (gitignored). The tools refuse to
  write anywhere else.
  - *Why:* the annotations hold patient data and the repository is public.
- **Changed items.** `sheets check` reports an item whose original or extracted text changed since the
  annotation. Such an item is not measured and is not fixed silently.
- **Sharing the set.** How the operators exchange the local golden set is `TODO(info-mancante)`.

### Annotation sheets (blind)

- **What `evaluation.sheets select` writes.** It writes `articles.csv`, `cases.csv` (one column per active
  `case_schema` field), `duplicates.csv` and `manifest.json` (references and hashes, not to be edited). The sheets
  show no output of the model, and the keys are neutral and in id order.
- **Candidates.** Every article of the chosen runs that passed the pre-filter, plus a fixed-seed sample of
  20 discarded ones.
  - *Why the discarded ones:* without negatives the sensitivity of the pre-filter is never measured.
- **Sheet encoding.** UTF-8 with BOM and the `;` separator, so the files open as columns in Excel and LibreOffice
  set to Italian.
- **Formulas from websites.** A cell from a website that starts with `=`, `+`, `-` or `@` is prefixed with `'`, so
  it never becomes a formula.
- **What `sheets import` accepts:**
  - `;` and `,` as separators;
  - UTF-8 with or without BOM;
  - yes/no (also `sì`);
  - dates as `YYYY-MM-DD` or `DD/MM/YYYY`, the form Excel shows.
- **What `sheets import` refuses:**
  - other encodings, with the hint "save it again as 'CSV UTF-8'";
  - edited keys or ids;
  - a case count that does not match `cases.csv`.
- **Errors.** Error messages never repeat a cell value.
- **Case alignment.** Annotated cases are matched to system cases by the code, deterministically: the pair
  agreeing on the most fields comes first, ties by position.

### Metrics (`evaluation/metrics.py`)

- **Screening.** Sensitivity and precision; a positive is `relevant`, and a pre-filter discard counts as a
  negative prediction.
  - A **failed call is "not judged"** (ADR 0012). It is counted apart by its true class, never as a negative.
  - The decision `safety_information` (ADR 0029) is counted separately.
- **Fields.** Case counts (matched, missed, spurious), then per field: correct, wrong, false fill (a value where
  the annotation has none) and omission.
  - Accuracy leaves out the fields both sides left empty.
  - Values are compared after Unicode NFC, case folding and collapsing spaces.
  - The metric measures the AI value, not the operator's correction.
- **Deduplication.** Pair precision and recall inside the golden set, for articles and for cases.
- **Operational.** From the audit trail of the chosen runs:
  - runs, articles by status and model calls by outcome;
  - `too_long`;
  - model time and input/output tokens per article.

  It holds counts only, never titles, text or values. **No money amounts**: prices are out of scope.
- **Naming of results.** Results on the synthetic set are called **"synthetic baseline"**, never calibration. On a
  real search without an annotated set only the operational metrics are reported, never accuracy or sensitivity.

### Token counts in the audit trail

- **Change.** `AgentDetails` gains `input_tokens` and `output_tokens`. Both are **optional** and non-negative, and
  are filled from what the service reports (`CallInfo`).
- **Which events.** They appear only in events that already existed: screening, extraction and case explanation.
  There is no new action and no migration (the column is JSON).
- **Compatibility.** Events written before T28 have no tokens and stay valid (tested).
- **T26 projection.** The projection (ADR 0025, `app/activity_policy.py`) reads only named keys of
  `agent_details` (`prompt_version`). The new keys appear neither in the Activity log nor in exports. This is tested
  with two events that differ only in tokens.
  - Showing them later would need a new projection version.
- *Why:* the cost per article could not be computed, because tokens were only in the worker logs, not tied to an
  article.

### End-to-end test

- **What runs.** `backend/tests/test_golden_pipeline.py` runs the whole search on PostgreSQL over the synthetic set
  `tests/golden/synthetic/`:
  - nine invented articles;
  - simulated scraper, OCR and model (`tests/golden_support.py: GoldenLLM`);
  - screening and extraction on.

  It then checks every metric. It runs in CI with the other backend tests.
- **Deliberate errors.** The simulated answers contain errors on purpose (one false negative, one false positive,
  one failed call, one wrong value, one false fill), so the metrics are not trivial.

### Manual tools (never in CI)

None of these tools changes a configuration file. Thresholds, weights and flags stay unchanged until T28b, which
changes them by a reviewed commit.

- **`python -m evaluation.calibrate articles|cases <golden.json>`** builds a table of precision and recall per
  threshold. It proposes the highest threshold that keeps the asked recall (default 1.0, sensitivity first).
  - **Articles:** it scores every golden pair with the shipped `compare_vectors`, with all thresholds at -1, so
    nothing is filtered and nothing is saved. Each of the three compositions is scored apart.
  - **Cases:** it uses the shipped `compare` under the shipped policy or a candidate file written by a person.
    The shipped policy has no weights, so nothing can be scored.
- **`python -m evaluation.prompt_regression screening|extraction <golden.json>`** builds the same input as the
  pipeline and calls `LLMProvider`. It writes nothing to the database or the audit trail and reports counts only.
  - Without `--call-model` nothing leaves the machine.
  - Each run with `--call-model` needs the requester's OK.
- **`python -m evaluation.sheets report --runs …`** gives the operational report of a real search.
- **Where they run.** `backend/evaluation/` is **not** copied into the image. To use it against the stack, mount
  it read-only into a one-off worker container (`infra/README.md`).

### Real checks (T28 A1–A4)

The checks run one at a time, each with a separate OK. A3 runs **only on an isolated local stack**. The procedure
is in `infra/README.md`.

- **A3 has two phases:**
  1. The first search runs with screening and extraction off and reports how many articles are `selected`.
  2. Only with the requester's OK, and only if at most **30** articles would reach the model, the flags go on.
     Over the cap, the products or sources are narrowed first.

  The cap holds by construction, not by an estimate.
- **Token ceiling.** The ceiling is 1.5 million input tokens.
- **Products.** Only the active substances already registered (`seed.sh` or Settings) are used: no new names,
  brands or synonyms.
- **Cases of the test search.** They are **never approved or rejected** (T30 allows approving real cases).

## Not decided (T28b and later)

- **Annotated golden set:** annotators, second reviewer, size, and how it is shared
  (`TODO(info-mancante)`).
- **Calibration:** the three article thresholds (`title_abstract_both`, `mixed`, `title_both`), the case weights,
  threshold, coverage floors, tolerances and primary versus extended retrieval.
- **Context length:** the deployment's context length. `check_azure` cannot measure it, so `MAX_INPUT_CHARACTERS`
  stays 200,000.
- **PV ratification:** of T21–T30, the final criteria and fields, and patient data retention.

## To change or undo it

- **Showing tokens.** Add the keys to a new projection version of ADR 0025. Never read them in the current one.
- **Removing tokens.** Drop the two fields from `AgentDetails` and `CallInfo.agent_details`. Events already
  written keep them, because the audit trail is append-only. The model must then accept extra keys or ignore
  them when reading.
- **A new format.** Write `golden-set/v2` with a new model. Keep v1 readable until the local sets are converted.
- **Storing text instead of hashes.** That would need a decision on patient data, and would still never be in
  git.
- **Changing what the tools propose.** Change `evaluation/calibrate.py` (the recall target or the grid). The
  configuration files stay untouched by any tool.
