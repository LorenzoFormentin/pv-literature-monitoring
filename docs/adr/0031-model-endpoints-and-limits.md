# ADR 0031 – Model endpoints, switches on, and limits on model calls

Status: accepted (DEV only). The Azure key was added; the requester asked to switch the models on without too many or
too large requests.

## Decision

- **Endpoints.** One key, no `api-version` (the v1 API needs none). `AZURE_OPENAI_LLM_ENDPOINT` and
  `AZURE_OPENAI_EMBEDDING_ENDPOINT` may each be the resource root or the full URL of the operation
  (`.../openai/v1/responses`, `.../openai/v1/embeddings`); the code reduces them to the root
  (`agent/azure.py: resource_root`). `AZURE_OPENAI_ENDPOINT` stays as the common fallback. The key still goes only over
  https to the resource root.
- **Switched on in the DEV `infra/.env`:** `SCREENING_ENABLED`, `EXTRACTION_ENABLED`, `INDEXING_ENABLED`,
  `SYNTHETIC_CLINICAL_APPROVAL_ENABLED` (ADR 0029). `CASE_EXPLANATION_ENABLED` stays off: its comparison policy is inactive.
- **Size.** `LLM_MAX_INPUT_CHARACTERS` (default 60 000, about 15 000 tokens, was a provisional 200 000): a longer
  article is not sent and ends as `screening_failed` / `too_long`, never cut. Output is capped by `max_output_tokens`
  (3 000 for the screening, 12 000 for the extraction). Embeddings only send a short description per record.
- **Number.** `SCREENING_MAX_ARTICLES_PER_SEARCH` (default 50): after that many judgements in one search the other
  articles stay `selected` and are screened by the next search. Each call already retries at most 3 times on errors and
  twice on an invalid answer.

## Limits

- Long reports (for example the regional medicines report, hundreds of pages) exceed the size limit and are not read
  by the model. Raise the limit only after checking the deployment's context length with `python -m agent.check_azure`.
- The count of judgements per search is not locked; the worker runs one task at a time.
- The values are first guesses, not measured against the deployment's quota.
