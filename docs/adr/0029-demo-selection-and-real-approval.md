# ADR 0029 – Selection since the last search, safety information, approval of real cases

Status: accepted (DEV only). Requester's decisions of 2026-12-08.

## Decision

- **Window.** A search reads what was published on or after the day the latest **succeeded** search began
  (`agent/discover.py: last_search_start`). With no earlier search the 12-month setting applies. This
  replaces the 31 December 2026 deadline of ADR 0013: a first search goes back 12 months, later ones only
  look at what is new. Limit: a source that failed in the last search is not read again for older items
  (`shortcut:` comment; upgrade with a window per source).
- **Screening v2** (`prompt screening/v2`, criteria file unchanged). Special situations (pregnancy,
  breastfeeding, overdose, misuse, medication error, off-label use, lack of efficacy and similar) count as
  `relevant` even without harm, so they go on to case extraction. A new decision `safety_information`
  covers safety news about a monitored product that is not a patient case (warning, recall, withdrawal,
  change of product information). It leaves the article `screened_out`, creates no case, and is visible
  **only** in the Activity log: the decision is on the `article.screened` event (result filter
  "safety_information"). Migration 0020 widens `ck_screening_decision`.
- **Formulation.** Search terms are the active ingredient, brand names and synonyms of a product; add the
  formulation as a synonym in Settings (e.g. "amiodarone tablets"). No new field.
- **Approval of real cases.** `SYNTHETIC_CLINICAL_APPROVAL_ENABLED` stays the only switch (name kept, to
  avoid a rename of an environment variable). Approval no longer needs `cases.synthetic_fixture` nor
  screening and extraction off. DEV is the only environment of real use. The coverage disclosure
  (ADR 0023) still must be confirmed by the operator before approving. The column stays, unused.

## Not decided

- The screening criteria and the PV team's view on non-case safety information remain placeholders;
  nothing is excluded by criterion today.
