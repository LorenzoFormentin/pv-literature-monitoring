# ADR 0012 – LLM and embedding providers, prompt registry

- Status: accepted; **not verified against Azure**, so the decisions about the API are provisional
- Date: 2026-12-05
- Ticket: T13

## Decisions

| # | Decision | Why | To change or undo it |
|---|---|---|---|
| 1 | Plain `httpx`, no vendor library. | Two REST calls, retries under our control, no new dependency. | Rewrite `agent/azure.py` with the `openai` package (needs approval, ADR 0001); useful for streaming, tools or Entra ID sign-in. |
| 2 | **v1 API**: `/openai/v1/responses` and `/openai/v1/embeddings`, synchronous like the OCR client. | Microsoft documents the v1 API without dated versions and recommends Responses. | Plan B, Chat Completions: only `agent/azure.py` and its tests change. |
| 3 | Interfaces `LLMProvider.generate(prompt, input_text, OutputModel)` and `EmbeddingProvider.embed(texts)` in `agent/providers.py`. | Callers never depend on the vendor. | Add another implementation. |
| 4 | **Strict structured output**: the JSON schema comes from the Pydantic model; keywords strict mode refuses are removed and still checked by Pydantic. Free-form objects (`dict[str, ...]`) are refused. | Answers that fit the schema, validated anyway (plan 6.1). | `strict_schema` in `agent/azure.py`. |
| 5 | Instructions and the text to analyse are sent apart. | Article text must not read as instructions. | – |
| 6 | `store: false` on every response request. | By default response data is kept 30 days. `store` is in the Responses reference. | Remove it from `AzureLLM.generate`. |
| 7 | No `temperature` and no `reasoning_effort`: the model defaults apply. | The documentation contradicts itself about `temperature` for this model. | **Open for T15.** |
| 8 | Prompts are files `agent/prompts/<name>/v<N>.md` with `$name` placeholders. The caller asks for an exact version; there is no "latest". The recorded version is `name@v<N>#<hash of the file>`. | A silent edit stays visible in the records. | `agent/prompt_registry.py`. A released prompt gets a new file, not an edit. |
| 9 | `model` in the results is what Azure reports; the deployment name only if it reports none. | It says what really answered. | `_model` in `agent/azure.py`. |
| 10 | Token counts and attempts are in `LLMResult` and in the logs, **not in the audit trail**: `AgentDetails` is unchanged. | The audit schema is closed (ADR 0003). | Extend `AgentDetails` in a later ticket. |
| 11 | `AZURE_OPENAI_API_VERSION` is optional and sent only when set. | The v1 API needs none. | `_AzureApi._send`. |
| 12 | The endpoint must be `https` and the resource root; redirects are not followed. | The key goes with every request. | `_AzureApi._check_configuration`. |
| 13 | Embeddings are sent 16 texts at a time. | Far under the request limits (2048 inputs, 300,000 tokens). | `EMBEDDING_BATCH`. |
| 14 | Test doubles live in `tests/fakes.py`, not in the image. | Tests never use the network (plan 11). | – |
| 15 | Model parameters in `app_settings` (plan 7.1) are not part of T13. | Nothing to configure yet and no screen. | **Open for T15.** |

## Retries, time limits and errors

| Case | Behaviour | `outcome` |
|---|---|---|
| Network error, timeout, 429, 5xx | up to 3 requests; waits 2 s and 4 s, or `Retry-After` up to 60 s | `unavailable` |
| Answer not matching the model, or unreadable | one more try (plan 6.1), then error | `invalid_output` |
| Other 4xx, redirect | no retry | `rejected` |
| Content filter, on the input (HTTP 400 `content_filter`) or on the answer | no retry | `filtered` |
| The model refuses | no retry | `refused` |
| Answer cut short | no retry | `incomplete` |
| Missing or unsafe configuration | nothing is sent | `not_configured` |

The timeout is `AZURE_OPENAI_TIMEOUT_SECONDS` (default 120).

**Worst case with the default:** one `generate` call is 2 answers × (3 requests × 120 s + 2 waits × 60 s) =
**960 s (16 minutes)**. One embeddings batch is 480 s, times the number of batches. The timeout bounds each step of a
request (connect, send, each read), not its total duration, so this is not a hard wall-clock limit. The Celery hard
limit is 1 hour: **T15 must set the time limits of its tasks with these figures in mind**.

A failure is `LLMError`, with `outcome`, the call information and `agent_details`. Neither its message nor the logs
hold what was sent or received, the key or the endpoint.

## Vocabulary of `outcome` for T14 and later

`agent_details.outcome` of an AI call is one of `agent.providers.Outcome`:
`succeeded`, `not_configured`, `unavailable`, `rejected`, `refused`, `filtered`, `incomplete`, `invalid_output`.

`too_long` (T15, provisional, ADR 0014) is also recorded when the text is over the limit and nothing is sent.

Everything but `succeeded` means **the article has not been judged**. `filtered` or `refused` in particular must never
be read as "no case": medical text can trigger a content filter. The error has to be visible (plan 6.1).

## Verified

On Windows 11 (Docker Desktop, WSL2), with a simulated service:

- 138 backend tests on a throwaway database.
- Memory **at rest**: worker 191 MiB and backend 82 MiB of 512 MiB. Not measured with real calls.
- Token counts have not been seen in the worker logs: nothing calls a model inside the worker yet.

## Not verified

- Nothing was run against Azure: no deployment or credentials yet.
- Structured output with `gpt-6-luna`: Microsoft's reasoning page lists the model, its structured-outputs page names
  no GPT-6 model.
- The reason values of `incomplete_details` and the `usage` field names were not read word for word in the reference.
- Whether `store: false` is enough for data protection has not been assessed.
- **Before real articles** (plan 12): data processing agreement, and a deployment in an EU region or Data Zone.
  **To be confirmed by whoever creates the deployment.**

## Changes after the first version

**2026-12-05 – the first model call is in T15, not T14.** T14 builds discover, fetch, extract_text and
keyword_prefilter (plan 6 and 10), and none of them calls a model: the first one is `llm_screening` in T15. Therefore:

- the real check (`python -m agent.check_azure`) and the data protection conditions (plan 12) are needed before T15,
  not before T14 (`PROGRESS.md`, `CLAUDE.md`, `infra/README.md`);
- the time limits of the tasks that call a model are a T15 job;
- the `outcome` vocabulary is for T14 and later: it is defined now so that the graph can be built on it, and is first
  written by T15;
- the section "Verified" was added, to record what was measured and what could not be observed.

**2026-12-06 – T15 built the first model call** (ADR 0014): outcomes become article states there, `too_long` was added
provisionally, and the time limits were kept. Nothing was run against Azure.

**2026-12-10 – T28 records the tokens** (ADR 0030): `CallInfo.agent_details` now also carries `input_tokens` and
`output_tokens` as the service reports them, optional, so the audit event of each call shows its cost in tokens.
Before, they were only in the worker logs. A failed call keeps the tokens it reported.

## Sources

Microsoft Learn, read on 2026-12-05:
[reasoning models](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/reasoning),
[structured outputs](https://learn.microsoft.com/azure/ai-foundry/openai/how-to/structured-outputs),
[API version lifecycle](https://learn.microsoft.com/azure/foundry/openai/api-version-lifecycle),
[embeddings](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/embeddings),
[Responses how-to](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/responses),
[Responses reference](https://learn.microsoft.com/en-us/rest/api/microsoft-foundry/azureopenai/responses?view=rest-microsoft-foundry-v1-preview).
