"""LLM and embeddings without network, for the tests of whatever uses the providers."""

import hashlib

from agent.prompt_registry import RenderedPrompt
from agent.providers import CallInfo, EmbeddingResult, LLMError, LLMOutput, LLMResult, Outcome


class FakeLLM:
    """Answers in the given order: a dict is validated as the output, an Outcome is raised.

    `tokens` = (input, output) reported for every call, as the real service does (ADR 0030).
    """

    def __init__(self, *answers: dict | Outcome, tokens: tuple[int, int] | None = None) -> None:
        self.answers = list(answers)
        self.tokens = tokens
        self.calls: list[tuple[RenderedPrompt, str]] = []

    def generate[T: LLMOutput](
        self, prompt: RenderedPrompt, input_text: str, output_model: type[T]
    ) -> LLMResult[T]:
        self.calls.append((prompt, input_text))
        answer = self.answers.pop(0)
        info = {"model": "fake-llm", "prompt_version": prompt.version, "attempts": 1}
        if self.tokens:
            info |= {"input_tokens": self.tokens[0], "output_tokens": self.tokens[1]}
        if isinstance(answer, Outcome):
            raise LLMError(answer, "fake failure", CallInfo(**info))
        return LLMResult(output=output_model.model_validate(answer), **info)


class FakeEmbeddings:
    """The same text always gets the same short vector."""

    def embed(self, texts: list[str]) -> EmbeddingResult:
        vectors = [[b / 255 for b in hashlib.sha256(t.encode()).digest()[:8]] for t in texts]
        return EmbeddingResult(vectors=vectors, model="fake-embeddings", attempts=1)
