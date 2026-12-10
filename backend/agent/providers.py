"""LLM and embeddings behind interfaces (CLAUDE.md). Callers depend on this module, never on a
vendor: results carry what the audit trail needs, failures are one explicit error (ADR 0012)."""

from dataclasses import dataclass
from enum import StrEnum
from typing import ClassVar, Protocol

from pydantic import BaseModel, ConfigDict

from agent.prompt_registry import RenderedPrompt
from app.audit import AgentDetails


class Outcome(StrEnum):
    """Vocabulary of `agent_details.outcome` for AI calls (ADR 0012)."""

    SUCCEEDED = "succeeded"
    NOT_CONFIGURED = "not_configured"
    UNAVAILABLE = "unavailable"
    REJECTED = "rejected"
    REFUSED = "refused"
    FILTERED = "filtered"
    INCOMPLETE = "incomplete"
    INVALID_OUTPUT = "invalid_output"
    # Provisional extension (ADR 0014): the text is over the limit, so nothing was sent.
    TOO_LONG = "too_long"


class LLMOutput(BaseModel):
    """Base of every structured output, nested objects included."""

    model_config = ConfigDict(extra="forbid")
    max_output_tokens: ClassVar[int | None] = None
    retry_in_provider: ClassVar[bool] = True


@dataclass(frozen=True, kw_only=True)
class CallInfo:
    """What is known about a call, successful or not."""

    model: str | None = None  # as reported by the service, else the deployment name
    prompt_version: str | None = None
    input_hash: str | None = None
    output_hash: str | None = None
    duration_ms: int = 0
    attempts: int = 0  # requests sent
    # Reported by the service; in the logs and, since T28, in agent_details (ADR 0030).
    input_tokens: int | None = None
    output_tokens: int | None = None

    def agent_details(self, outcome: Outcome) -> AgentDetails:
        return AgentDetails(
            model=self.model,
            prompt_version=self.prompt_version,
            input_hash=self.input_hash,
            output_hash=self.output_hash,
            duration_ms=self.duration_ms,
            outcome=outcome,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
        )


@dataclass(frozen=True, kw_only=True)
class LLMResult[T: LLMOutput](CallInfo):
    output: T


@dataclass(frozen=True, kw_only=True)
class EmbeddingResult(CallInfo):
    vectors: list[list[float]]  # one per text, in the same order


class LLMError(Exception):
    """A call to a model failed. The message never holds what was sent or received."""

    def __init__(self, outcome: Outcome, message: str, info: CallInfo) -> None:
        super().__init__(f"{outcome}: {message}")
        self.outcome = outcome
        self.info = info

    @property
    def agent_details(self) -> AgentDetails:
        return self.info.agent_details(self.outcome)


class LLMProvider(Protocol):
    def generate[T: LLMOutput](
        self, prompt: RenderedPrompt, input_text: str, output_model: type[T]
    ) -> LLMResult[T]:
        """Answer about input_text following the prompt, validated as output_model."""
        ...


class EmbeddingProvider(Protocol):
    def embed(self, texts: list[str]) -> EmbeddingResult: ...
