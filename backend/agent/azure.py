"""Azure OpenAI, v1 REST API: /openai/v1/responses and /openai/v1/embeddings (ADR 0012).

Everything specific to the vendor stays here, so another API (e.g. Chat Completions) or another
service can replace it without touching the callers.
"""

import hashlib
import json
import logging
import re
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr, ValidationError

from agent.prompt_registry import RenderedPrompt
from agent.providers import CallInfo, EmbeddingResult, LLMError, LLMOutput, LLMResult, Outcome
from app.config import Settings

logger = logging.getLogger("agent.llm")

SEND_ATTEMPTS = 3  # network errors, timeouts, 429 and 5xx
ANSWER_ATTEMPTS = 2  # an answer that does not validate gets one more try (plan 6.1)
MAX_WAIT_SECONDS = 60.0
EMBEDDING_BATCH = 16  # well under the 2048 inputs and 300k tokens limit of one request

# Keywords strict mode does not accept; Pydantic still enforces them on the answer.
_UNSUPPORTED = frozenset(
    "default minLength maxLength pattern format minimum maximum exclusiveMinimum exclusiveMaximum "
    "multipleOf patternProperties unevaluatedProperties propertyNames minProperties maxProperties "
    "unevaluatedItems contains minContains maxContains minItems maxItems uniqueItems".split()
)


class _Failure(Exception):
    def __init__(self, outcome: Outcome, message: str) -> None:
        super().__init__(message)
        self.outcome = outcome
        self.message = message


def strict_schema(output_model: type[LLMOutput]) -> dict[str, Any]:
    """JSON schema of the model as strict mode wants it: every field required, nothing extra."""

    def clean(node: Any) -> Any:
        if isinstance(node, list):
            return [clean(item) for item in node]
        if not isinstance(node, dict):
            return node
        result: dict[str, Any] = {}
        for key, value in node.items():
            if key in ("properties", "$defs"):  # their keys are names, not keywords
                result[key] = {name: clean(sub) for name, sub in value.items()}
            elif key not in _UNSUPPORTED:
                result[key] = clean(value)
        if result.get("type") == "object":
            if "properties" not in result:
                raise ValueError(f"{output_model.__name__}: free-form objects are not supported")
            result["required"] = list(result["properties"])
            result["additionalProperties"] = False
        return result

    return clean(output_model.model_json_schema())


class _AzureApi:
    def __init__(
        self,
        endpoint: str,
        api_key: SecretStr,
        deployment: str,
        api_version: str = "",
        timeout_seconds: float = 120,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.endpoint = endpoint.strip().rstrip("/")
        self.api_key = api_key
        self.deployment = deployment.strip()
        self.api_version = api_version.strip()
        self.timeout_seconds = timeout_seconds
        self.transport = transport
        self.sleep = sleep

    def _check_configuration(self) -> None:
        if not (self.endpoint and self.api_key.get_secret_value() and self.deployment):
            raise _Failure(Outcome.NOT_CONFIGURED, "set the AZURE_OPENAI_* variables in infra/.env")
        parts = urlsplit(self.endpoint)
        # The key goes with every request: only the resource root, only over https.
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.path:
            raise _Failure(
                Outcome.NOT_CONFIGURED,
                "the Azure endpoint must be an https resource URL",
            )

    def _send(
        self, path: str, body: dict[str, Any], sent: list[int], attempts: int = SEND_ATTEMPTS
    ) -> dict[str, Any]:
        """POST with retries. sent[0] counts the requests."""
        params = {"api-version": self.api_version} if self.api_version else None
        with httpx.Client(
            base_url=f"{self.endpoint}/openai/v1/",
            headers={"api-key": self.api_key.get_secret_value()},
            timeout=self.timeout_seconds,
            transport=self.transport,
        ) as http:
            for attempt in range(1, attempts + 1):
                sent[0] += 1
                wait = float(2**attempt)
                try:
                    response = http.post(path, json=body, params=params)
                except httpx.TransportError as error:
                    problem = f"the service did not answer ({type(error).__name__})"
                except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
                    raise _Failure(Outcome.REJECTED, type(error).__name__) from None
                else:
                    if response.status_code == 200:
                        return _json_object(response)
                    code = _error_code(response)
                    if code == "content_filter":
                        raise _Failure(Outcome.FILTERED, "the content filter blocked the input")
                    problem = f"HTTP {response.status_code} {code}".rstrip()
                    if response.status_code != 429 and response.status_code < 500:
                        raise _Failure(Outcome.REJECTED, problem)
                    wait = _retry_after(response, wait)
                if attempt < attempts:
                    self.sleep(min(wait, MAX_WAIT_SECONDS))
        raise _Failure(Outcome.UNAVAILABLE, f"{problem} after {attempts} attempts")


def _json_object(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise _Failure(Outcome.INVALID_OUTPUT, "the response is not a JSON object")
    return data


def _error_code(response: httpx.Response) -> str:
    """Only the short code: an error message may repeat what was sent."""
    try:
        code = response.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return ""
    return code if isinstance(code, str) and re.fullmatch(r"[\w.-]{1,64}", code) else ""


def _retry_after(response: httpx.Response, otherwise: float) -> float:
    try:
        seconds = float(response.headers["retry-after"])
    except (KeyError, ValueError):
        return otherwise
    return seconds if seconds >= 0 else otherwise


def _answer_text(data: dict[str, Any]) -> str:
    """The text of a Responses API answer, or why there is none."""
    status = data.get("status")
    if status != "completed":
        reason = (data.get("incomplete_details") or {}).get("reason")
        code = (data.get("error") or {}).get("code")
        if "content_filter" in (reason, code):
            raise _Failure(Outcome.FILTERED, "the content filter blocked the answer")
        if status == "incomplete":
            raise _Failure(Outcome.INCOMPLETE, "the answer was cut short")
        raise _Failure(Outcome.UNAVAILABLE, "the service could not produce an answer")
    parts = [
        part
        for item in data.get("output") or []
        if item.get("type") == "message"
        for part in item.get("content") or []
    ]
    if any(part.get("type") == "refusal" for part in parts):
        raise _Failure(Outcome.REFUSED, "the model refused to answer")
    text = "".join(part.get("text", "") for part in parts if part.get("type") == "output_text")
    if not text:
        raise _Failure(Outcome.INVALID_OUTPUT, "the answer holds no text")
    return text


def _model(data: dict[str, Any], otherwise: str | None) -> str | None:
    """The model the service says answered, else what was known before."""
    model = data.get("model")
    return model if isinstance(model, str) and model.strip() else otherwise


def _hash(value: Any) -> str:
    data = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    return hashlib.sha256(data.encode()).hexdigest()


def _add(total: int | None, usage: Any, name: str) -> int | None:
    value = usage.get(name) if isinstance(usage, dict) else None
    return (total or 0) + value if isinstance(value, int) else total


def _elapsed(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _log(kind: str, outcome: Outcome, info: CallInfo) -> None:
    logger.info(
        "%s call outcome=%s model=%s prompt=%s attempts=%d duration_ms=%d "
        "input_tokens=%s output_tokens=%s",
        kind,
        outcome,
        info.model,
        info.prompt_version,
        info.attempts,
        info.duration_ms,
        info.input_tokens,
        info.output_tokens,
    )


class AzureLLM(_AzureApi):
    """LLMProvider on the Responses API, with structured output."""

    def generate[T: LLMOutput](
        self, prompt: RenderedPrompt, input_text: str, output_model: type[T]
    ) -> LLMResult[T]:
        request = {
            "instructions": prompt.instructions,
            "input": input_text,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": output_model.__name__,
                    "strict": True,
                    "schema": strict_schema(output_model),
                }
            },
        }
        if output_model.max_output_tokens is not None:
            request["max_output_tokens"] = output_model.max_output_tokens
        answer_attempts = ANSWER_ATTEMPTS if output_model.retry_in_provider else 1
        send_attempts = SEND_ATTEMPTS if output_model.retry_in_provider else 1
        started = time.monotonic()
        sent = [0]
        model = self.deployment or None
        output_hash = input_tokens = output_tokens = None

        def info() -> dict[str, Any]:
            return {
                "model": model,
                "prompt_version": prompt.version,
                "input_hash": _hash(request),
                "output_hash": output_hash,
                "duration_ms": _elapsed(started),
                "attempts": sent[0],
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
            }

        try:
            self._check_configuration()
            for attempt in range(1, answer_attempts + 1):
                try:
                    # store: the service must not keep the request and the answer.
                    data = self._send(
                        "responses",
                        {"model": self.deployment, "store": False, **request},
                        sent,
                        send_attempts,
                    )
                    model = _model(data, model)
                    usage = data.get("usage")
                    input_tokens = _add(input_tokens, usage, "input_tokens")
                    output_tokens = _add(output_tokens, usage, "output_tokens")
                    try:
                        text = _answer_text(data)
                    except (AttributeError, TypeError):
                        raise _Failure(
                            Outcome.INVALID_OUTPUT, "the response has an unexpected shape"
                        ) from None
                    output_hash = _hash(text)
                    try:
                        output = output_model.model_validate_json(text)
                    except ValidationError:
                        # Not chained: a validation error quotes the answer.
                        raise _Failure(
                            Outcome.INVALID_OUTPUT,
                            f"the answer does not match {output_model.__name__}",
                        ) from None
                except _Failure as failure:
                    if failure.outcome is Outcome.INVALID_OUTPUT and attempt < answer_attempts:
                        continue
                    raise
                result = LLMResult(output=output, **info())
                _log("llm", Outcome.SUCCEEDED, result)
                return result
            raise AssertionError("unreachable")
        except _Failure as failure:
            call = CallInfo(**info())
            _log("llm", failure.outcome, call)
            raise LLMError(failure.outcome, failure.message, call) from None


class AzureEmbeddings(_AzureApi):
    """EmbeddingProvider."""

    def embed(self, texts: list[str]) -> EmbeddingResult:
        if not texts or not all(text.strip() for text in texts):
            raise ValueError("Embeddings need at least one text and no blank ones")
        started = time.monotonic()
        sent = [0]
        model = self.deployment or None
        input_tokens = None
        vectors: list[list[float]] = []

        def info() -> dict[str, Any]:
            return {
                "model": model,
                "input_hash": _hash(texts),
                "duration_ms": _elapsed(started),
                "attempts": sent[0],
                "input_tokens": input_tokens,
            }

        try:
            self._check_configuration()
            for first in range(0, len(texts), EMBEDDING_BATCH):
                batch = texts[first : first + EMBEDDING_BATCH]
                data = self._send("embeddings", {"model": self.deployment, "input": batch}, sent)
                model = _model(data, model)
                input_tokens = _add(input_tokens, data.get("usage"), "prompt_tokens")
                vectors += _vectors(data, len(batch))
        except _Failure as failure:
            call = CallInfo(**info())
            _log("embedding", failure.outcome, call)
            raise LLMError(failure.outcome, failure.message, call) from None
        result = EmbeddingResult(vectors=vectors, output_hash=_hash(vectors), **info())
        _log("embedding", Outcome.SUCCEEDED, result)
        return result


def _vectors(data: dict[str, Any], expected: int) -> list[list[float]]:
    try:
        items = sorted(data["data"], key=lambda item: item["index"])
        vectors = [[float(x) for x in item["embedding"]] for item in items]
        indexes = [item["index"] for item in items]
    except (KeyError, TypeError, ValueError):
        indexes, vectors = [], []
    if indexes != list(range(expected)) or not all(vectors):
        raise _Failure(Outcome.INVALID_OUTPUT, "the embeddings do not match the texts")
    return vectors


_OPERATIONS = re.compile(r"/openai(/v1)?(/(responses|embeddings))?/*$")


def resource_root(endpoint: str) -> str:
    """The resource root of an endpoint written as the root or as the URL of one operation."""
    return _OPERATIONS.sub("", endpoint.strip()).rstrip("/")


def azure_llm(settings: Settings) -> AzureLLM:
    return AzureLLM(
        resource_root(settings.azure_openai_llm_endpoint or settings.azure_openai_endpoint),
        settings.azure_openai_api_key,
        settings.azure_openai_llm_deployment,
        settings.azure_openai_api_version,
        settings.azure_openai_timeout_seconds,
    )


def azure_embeddings(settings: Settings) -> AzureEmbeddings:
    return AzureEmbeddings(
        resource_root(settings.azure_openai_embedding_endpoint or settings.azure_openai_endpoint),
        settings.azure_openai_api_key,
        settings.azure_openai_embedding_deployment,
        settings.azure_openai_api_version,
        settings.azure_openai_timeout_seconds,
    )
