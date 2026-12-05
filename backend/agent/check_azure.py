"""Manual check against the real Azure OpenAI deployments, never run by CI (ADR 0012):

    python -m agent.check_azure

One LLM call and one embeddings call on invented text. Prints no endpoint, key or deployment name.
"""

import sys

from agent.azure import azure_embeddings, azure_llm
from agent.prompt_registry import load_prompt
from agent.providers import EmbeddingProvider, LLMError, LLMOutput, LLMProvider
from app.config import Settings

# Invented on purpose: no patient data and no article text ever goes through this script.
SENTENCE = "The test cube on the table is blue."


class ConnectionCheck(LLMOutput):
    colour: str


def check(llm: LLMProvider, embeddings: EmbeddingProvider) -> bool:
    ok = True
    try:
        answer = llm.generate(
            load_prompt("connection_check", 1).render(), SENTENCE, ConnectionCheck
        )
        print(
            f"LLM: structured output works. model={answer.model} prompt={answer.prompt_version} "
            f"attempts={answer.attempts} duration_ms={answer.duration_ms} "
            f"tokens={answer.input_tokens}/{answer.output_tokens} colour={answer.output.colour!r}"
        )
    except LLMError as error:
        ok = False
        print(f"LLM: FAILED, {error} (attempts={error.info.attempts})")
    try:
        result = embeddings.embed([SENTENCE])
        print(
            f"Embeddings: work. model={result.model} dimensions={len(result.vectors[0])} "
            f"attempts={result.attempts} duration_ms={result.duration_ms}"
        )
    except LLMError as error:
        ok = False
        print(f"Embeddings: FAILED, {error} (attempts={error.info.attempts})")
    return ok


if __name__ == "__main__":
    settings = Settings()
    sys.exit(0 if check(azure_llm(settings), azure_embeddings(settings)) else 1)
