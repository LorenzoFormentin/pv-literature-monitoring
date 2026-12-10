"""The Azure adapter against a simulated service: no network, invented values only."""

import json
import logging
import traceback
from collections.abc import Callable

import httpx
import pytest
from pydantic import Field, SecretStr

from agent.azure import EMBEDDING_BATCH, AzureEmbeddings, AzureLLM, strict_schema
from agent.prompt_registry import RenderedPrompt
from agent.providers import LLMError, LLMOutput, Outcome

KEY = "invented-key-123"
SECRET_TEXT = "invented sentence nobody may see"
PROMPT = RenderedPrompt("Answer.", "sample@v1#00000000")


class Item(LLMOutput):
    name: str = Field(max_length=5)
    note: str | None = None


class Answer(LLMOutput):
    format: str  # a field named like a schema keyword must stay
    items: list[Item]


GOOD = {"format": "x", "items": [{"name": "a", "note": None}]}


def reply(text: str, **extra: object) -> httpx.Response:
    message = {"type": "message", "content": [{"type": "output_text", "text": text}]}
    return httpx.Response(
        200,
        json={
            "status": "completed",
            "model": "served-model",
            "output": [{"type": "reasoning"}, message],
            "usage": {"input_tokens": 10, "output_tokens": 3},
        }
        | extra,
    )


class Service:
    """Serves the given responses in order and remembers requests and waits."""

    def __init__(self, *responses: httpx.Response | Exception) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []
        self.waits: list[float] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def client[T](self, kind: Callable[..., T] = AzureLLM, **overrides: object) -> T:
        options = {
            "endpoint": "https://resource.example.test/",
            "api_key": SecretStr(KEY),
            "deployment": "my-deployment",
            "transport": httpx.MockTransport(self),
            "sleep": self.waits.append,
        }
        return kind(**(options | overrides))


def failure(service: Service, **overrides: object) -> LLMError:
    with pytest.raises(LLMError) as caught:
        service.client(**overrides).generate(PROMPT, SECRET_TEXT, Answer)
    error = caught.value
    shown = "".join(traceback.format_exception(error))
    assert KEY not in shown and SECRET_TEXT not in shown
    return error


def test_request_and_result() -> None:
    service = Service(reply(json.dumps(GOOD)))
    result = service.client().generate(PROMPT, SECRET_TEXT, Answer)
    request = service.requests[0]
    assert str(request.url) == "https://resource.example.test/openai/v1/responses"
    assert request.headers["api-key"] == KEY
    body = json.loads(request.content)
    assert body["model"] == "my-deployment"
    assert body["store"] is False
    assert (body["instructions"], body["input"]) == ("Answer.", SECRET_TEXT)
    assert body["text"]["format"]["strict"] is True
    assert "temperature" not in body and "reasoning" not in body
    assert result.output.items[0].name == "a"
    assert (result.model, result.prompt_version) == ("served-model", "sample@v1#00000000")
    assert (result.attempts, result.input_tokens, result.output_tokens) == (1, 10, 3)
    details = result.agent_details(Outcome.SUCCEEDED)
    assert details.outcome == "succeeded" and details.input_hash and details.output_hash


def test_strict_schema() -> None:
    schema = strict_schema(Answer)
    assert schema["required"] == ["format", "items"]
    assert schema["additionalProperties"] is False
    item = schema["$defs"]["Item"]
    assert item["required"] == ["name", "note"]
    assert "maxLength" not in item["properties"]["name"]
    assert "default" not in item["properties"]["note"]

    class Free(LLMOutput):
        values: dict[str, str]

    with pytest.raises(ValueError, match="free-form"):
        strict_schema(Free)


def test_api_version_is_sent_only_when_set() -> None:
    service = Service(reply(json.dumps(GOOD)))
    service.client(api_version="preview").generate(PROMPT, "x", Answer)
    assert service.requests[0].url.params["api-version"] == "preview"


@pytest.mark.parametrize("bad", ["not json", json.dumps({"format": SECRET_TEXT})])
def test_an_invalid_answer_gets_one_more_try(bad: str) -> None:
    service = Service(reply(bad), reply(json.dumps(GOOD)))
    result = service.client().generate(PROMPT, "x", Answer)
    assert (result.attempts, result.input_tokens) == (2, 20)

    error = failure(Service(reply(bad), reply(bad)))
    assert (error.outcome, error.info.attempts) == (Outcome.INVALID_OUTPUT, 2)
    assert error.agent_details.outcome == "invalid_output"
    assert error.agent_details.prompt_version == PROMPT.version


def test_a_response_of_an_unexpected_shape_is_an_invalid_answer() -> None:
    odd = httpx.Response(200, json={"status": "completed", "model": 7, "output": ["?"]})
    error = failure(Service(odd, odd))
    assert (error.outcome, error.info.model) == (Outcome.INVALID_OUTPUT, "my-deployment")


def test_temporary_problems_are_retried() -> None:
    service = Service(
        httpx.ConnectTimeout("slow"),
        httpx.Response(429, headers={"retry-after": "7"}),
        reply(json.dumps(GOOD)),
    )
    assert service.client().generate(PROMPT, "x", Answer).attempts == 3
    assert service.waits == [2, 7]


def test_temporary_problems_end_as_unavailable() -> None:
    service = Service(*[httpx.Response(503, headers={"retry-after": "999"})] * 3)
    error = failure(service)
    assert (error.outcome, error.info.attempts) == (Outcome.UNAVAILABLE, 3)
    assert service.waits == [60, 60]


@pytest.mark.parametrize(
    ("response", "outcome"),
    [
        (httpx.Response(401, json={"error": {"code": "401", "message": SECRET_TEXT}}), "rejected"),
        (httpx.Response(302, headers={"location": "https://elsewhere.test"}), "rejected"),
        (httpx.Response(400, json={"error": {"code": "content_filter"}}), "filtered"),
        (reply("", status="incomplete", incomplete_details={"reason": "content_filter"}),
         "filtered"),
        (reply("{", status="incomplete", incomplete_details={"reason": "max_output_tokens"}),
         "incomplete"),
        (reply("", status="failed", error={"code": "server_error"}), "unavailable"),
        (reply("", output=[{"type": "message", "content": [{"type": "refusal"}]}]), "refused"),
    ],
)  # fmt: skip
def test_final_failures_are_not_retried(response: httpx.Response, outcome: str) -> None:
    error = failure(Service(response))
    assert (error.outcome, error.info.attempts) == (outcome, 1)


@pytest.mark.parametrize(
    "overrides",
    [
        {"endpoint": ""},
        {"api_key": SecretStr("")},
        {"deployment": " "},
        {"endpoint": "http://resource.example.test"},
        {"endpoint": "https://resource.example.test/openai/v1"},
    ],
)
def test_missing_or_unsafe_configuration_sends_nothing(overrides: dict) -> None:
    service = Service()
    error = failure(service, **overrides)
    assert error.outcome == Outcome.NOT_CONFIGURED
    assert not service.requests


def test_tokens_and_attempts_are_logged_without_content(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="agent.llm")
    Service(reply(json.dumps(GOOD))).client().generate(PROMPT, SECRET_TEXT, Answer)
    assert "attempts=1" in caplog.text and "input_tokens=10" in caplog.text
    assert SECRET_TEXT not in caplog.text and KEY not in caplog.text


def vectors(count: int) -> httpx.Response:
    data = [{"index": i, "embedding": [float(i), 1.0]} for i in reversed(range(count))]
    return httpx.Response(
        200, json={"model": "served", "data": data, "usage": {"prompt_tokens": count}}
    )


def test_embeddings_are_sent_in_batches_and_kept_in_order() -> None:
    service = Service(vectors(EMBEDDING_BATCH), vectors(2))
    texts = [f"text {i}" for i in range(EMBEDDING_BATCH + 2)]
    result = service.client(AzureEmbeddings).embed(texts)
    assert str(service.requests[0].url).endswith("/openai/v1/embeddings")
    assert json.loads(service.requests[1].content)["input"] == texts[EMBEDDING_BATCH:]
    assert [v[0] for v in result.vectors] == [*range(EMBEDDING_BATCH), 0, 1]
    assert (result.model, result.attempts, result.input_tokens) == ("served", 2, 18)


def test_embeddings_failures() -> None:
    with pytest.raises(ValueError):
        Service().client(AzureEmbeddings).embed(["a", " "])
    with pytest.raises(LLMError) as caught:
        Service(vectors(1)).client(AzureEmbeddings).embed(["a", "b"])
    assert caught.value.outcome == Outcome.INVALID_OUTPUT


def test_an_endpoint_may_be_the_root_or_the_url_of_an_operation() -> None:
    from agent.azure import resource_root

    root = "https://resource.example.test"
    for written in (
        root,
        f"{root}/",
        f"{root}/openai/v1",
        f"{root}/openai/v1/responses",
        f"{root}/openai/v1/embeddings/",
    ):
        assert resource_root(written) == root


def test_each_model_uses_its_own_endpoint_then_the_common_one() -> None:
    from agent.azure import azure_embeddings, azure_llm
    from app.config import Settings

    settings = Settings(
        azure_openai_endpoint="https://common.example.test",
        azure_openai_llm_endpoint="https://llm.example.test/openai/v1/responses",
    )
    assert azure_llm(settings).endpoint == "https://llm.example.test"
    assert azure_embeddings(settings).endpoint == "https://common.example.test"
