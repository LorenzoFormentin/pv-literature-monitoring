# ADR 0014 – llm_screening: versioned criteria, outcomes and the enabling flag

- Status: accepted, **provisional**; **not verified against Azure** (no credentials, `check_azure` never run)
- Date: 2026-12-06
- Ticket: T15

## Context

`llm_screening` (plan §6, node 6) is the first node that calls a model. It follows `keyword_prefilter`, only for the
articles the pre-filter selected, and decides whether the article describes a possible adverse event for a monitored
product and whether an exclusion criterion applies. The exclusion criteria are **not defined** (plan §12): the set
written here is a placeholder, and the ICSR minimum criteria are **not** applied (plan §1, decision 6).

## Decisions

| # | Decision | Why | To change or undo it |
|---|---|---|---|
| 1 | **Criteria are versioned files** `agent/criteria/v<N>.json` (`id` + `text`); the active number is `app_settings.screening_criteria_version` (default 1). The recorded version is `v<N>#<hash of the file>`. A released file is never edited. | Same pattern as the prompts: a silent edit stays visible; a change is a reviewed pull request. | Move the content to a table with a screen (needs audit actions, endpoints and a Figma flow for versions and approval). The only link is the version string. |
| 2 | **Set v1 has no criteria** and a `TODO(info-mancante)`. The prompt then says: do not exclude for any reason other than "no possible adverse event". | The team has not defined them; nothing is invented. | Add `v2.json` and set the number in `app_settings`. |
| 3 | Prompt `agent/prompts/screening/v1.md`, requested by exact version in `agent/screening.py`. Products and criteria are variables; the article is sent apart, as numbered blocks `[n] text`, with title, journal and year. Doubt means `relevant` (plan 6.1). | ADR 0012, decisions 5 and 8. | New `v2.md` and the constant `PROMPT`. |
| 4 | **Output** (`ScreeningOutput`, Pydantic, strict): `decision` (`relevant`, `not_relevant`, `excluded`), `reason`, `excluded_by` (criteria ids) and `passages` (block numbers). `excluded` needs at least one criterion, the others none. An unknown criterion id makes the answer unusable (`invalid_output`). | Structured, validated, traceable (CLAUDE.md). | `agent/screening.py`. |
| 5 | **Page and position come from the extraction**, never from the model: the model gives block numbers, the code looks them up and drops the unknown ones. | A model cannot be trusted to copy coordinates. | – |
| 6 | New table **`screening_results`** (migration 0009, plan §7.1): one row per judgement, with decision, reason, criteria, passages, criteria version, prompt version and model. A call that did not judge leaves only an audit event. | The case detail will show the reason (T17 onwards); history is kept if an article is judged again. | Downgrade 0009. |
| 7 | **Outcome → article status.** `succeeded` + `relevant` → `screened_in`; `succeeded` + `not_relevant` or `excluded` → `screened_out`. Any other outcome (`not_configured`, `unavailable`, `rejected`, `refused`, `filtered`, `incomplete`, `invalid_output`, `too_long`) → **`screening_failed`: not judged**, never "excluded" and never "no case". | ADR 0012: a failed call is not an answer. | `screen_article`. |
| 8 | New audit action **`article.screening_failed`** (reason and `new_value` required). Successes use the existing `article.screened`. Both carry model, prompt version, input and output hash, duration, outcome, and in `new_value` the **criteria version** and the hash of the product list. | Closed catalogue (ADR 0003). | `app/audit.py`. |
| 9 | **`too_long`: provisional extension of the ADR 0012 vocabulary** (confirmed in the T15 plan review). Above `MAX_INPUT_CHARACTERS` the text is not sent and not cut. | A silent cut could hide a case. | `agent.providers.Outcome`. |
| 10 | `MAX_INPUT_CHARACTERS` = **200,000, provisional**. `TODO(info-mancante)`: context length of the deployment; change it after `python -m agent.check_azure`. | The real value is unknown. | `agent/screening.py`. |
| 11 | **`SCREENING_ENABLED`, default `false`** (`infra/.env`, worker). While false nothing is sent, the article stays `selected` and no event is written. | Plan §12: no article text goes to the model before the data processing agreement and an EU region or Data Zone are confirmed. | Set it to `true` **only after whoever creates the deployment has confirmed both**. |
| 12 | The search summary reports the screening: `screening_enabled`, `screened_in`, `screened_out`, `screening_failed` (of this search) and **`awaiting_screening`** (articles still `selected`, earlier searches included). `not_judged` no longer counts them. | With the flag off a search must not look complete. | `finish_search`. |
| 13 | `selected` is no longer final: it waits for the screening. `keyword_prefilter` and `extract_text` skip what is already done, so a waiting article is neither read nor selected again. A search starts the screening of the articles already `selected` by T14 when it is enabled. | Idempotent nodes (ADR 0013, decision 4). | `AWAITING_SCREENING` in `agent/graph.py`. |
| 14 | A search does not start if the active criteria or the prompt cannot be read (run `failed`, reason recorded). | One clear error instead of one per article. | `check_ready`. |
| 15 | `temperature` and `reasoning_effort` are **still not sent**; model parameters in `app_settings` (plan §7.1) are **not built**. | Nothing to configure before `check_azure` and the golden set (T28). | ADR 0012, decision 7. |
| 16 | Time limits **unchanged**: `article.process` 6 h soft covers a long scan plus the worst case of one call (16 minutes, ADR 0012); `search.run` 50 min makes no call; `visibility_timeout` 12 h. A soft limit during a call leaves the article `selected`, taken again by the next search. | The call lives inside the existing task. | `app/worker.py`. |
| 17 | The Settings page "Model criteria" is **not changed**: sample data. | No Figma flow for versions and approval. | – |
| 18 | Articles already judged are **not judged again** when criteria or prompt change; each result keeps the versions used. | Not in the plan. | See "Open points". |

## Changed in T16 (ADR 0015)

`screened_in` is no longer a final status: it waits for the case extraction. The counts of a run gained the extraction
keys, and `not_judged` no longer counts `screened_in`.

## Open points

- **Safety information that is not a case, and special situations** (pregnancy, overdose, medication error, off-label
  use, lack of efficacy) risk ending as `not_relevant`: v1 only asks for "possible adverse events for the monitored
  products". **To decide with the PV team before real use.** Behaviour not changed.
- **No retry cap:** an article in `screening_failed` is sent again at every search. Errors that will not change
  (`filtered`, `refused`, `rejected`, `too_long`) repeat the cost every time.
- With `SCREENING_ENABLED=true` and no Azure values every search writes one `screening_failed` (`not_configured`) per
  waiting article.
- The model's `reason` is stored in `screening_results` and in the append-only audit trail. The prompt asks not to copy
  patient identifiers, which is not guaranteed.
- Reassessing articles already judged when criteria or prompt change is not designed.
- Not verified: structured output with `gpt-6-luna`, the real context length, real token use and duration.

## Verified (2026-12-06, Windows)

- 194 backend tests on PostgreSQL, model simulated (`tests/fakes.py`): every outcome, `too_long`, an unknown
  criterion, the flag off and then on, unreadable criteria, counts, passages and versions in the records.
- Throwaway container stack with real OCR on an invented PDF: migration 0009; flag off: article `selected`,
  `awaiting_screening` 1, no model reached; flag on without Azure values: `screening_failed` with `not_configured`.
- Worker memory (limit 512 MiB): 250 MiB after start, **peak 375 MiB** (T14: 306 MiB; includes file cache), no
  out-of-memory kill.

**Not verified:** any call to Azure, macOS, arm64 images.
