"""The synthetic golden set of the repository and a model that answers it (T28, ADR 0030).

Everything here is invented. The answers contain deliberate errors, so the metrics they give
are a "synthetic baseline": they test the measuring, they say nothing about the real model.
"""

import json
from pathlib import Path

from agent.prompt_registry import RenderedPrompt
from agent.providers import CallInfo, LLMError, LLMOutput, LLMResult, Outcome
from evaluation.golden import GoldenSet, load

SYNTHETIC = Path(__file__).resolve().parents[2] / "tests" / "golden" / "synthetic"
TOKENS = (1000, 50)  # invented counts the simulated service reports for every call


def synthetic_set() -> GoldenSet:
    return load(SYNTHETIC / "golden.json")


def simulated_answers() -> dict:
    data = json.loads((SYNTHETIC / "simulated_answers.json").read_text(encoding="utf-8"))
    data.pop("_comment")
    return data


class GoldenLLM:
    """Answers each synthetic article with its simulated answer, whatever the order of the calls.

    The article is recognised by the longest of its text blocks found in the input. `fields` is
    the active case schema as (key, derived_from) pairs, used to build full extraction answers.
    """

    def __init__(self, golden: GoldenSet, fields: list[tuple[str, str | None]] = ()) -> None:
        self.answers = simulated_answers()
        self.signatures = {a.key: a.text[-1] for a in golden.articles}
        self.fields = list(fields)
        self.calls: list[tuple[str, str]] = []

    def _key(self, input_text: str) -> str:
        found = [k for k, s in self.signatures.items() if s in input_text]
        return max(found, key=lambda k: len(self.signatures[k]))

    def _extraction(self, cases: list[dict]) -> dict:
        return {
            "cases": [
                {
                    "fields": [
                        {
                            "key": key,
                            "value": case.get(key),
                            # A value rests on block 0 (the fake OCR gives one block); a derived
                            # value (a proposal) rests on the field it derives from.
                            "passages": [0] if case.get(key) and not derived else [],
                        }
                        for key, derived in self.fields
                    ]
                }
                for case in cases
            ]
        }

    def generate[T: LLMOutput](
        self, prompt: RenderedPrompt, input_text: str, output_model: type[T]
    ) -> LLMResult[T]:
        key = self._key(input_text)
        stage = "screening" if output_model.__name__ == "ScreeningOutput" else "cases"
        self.calls.append((key, stage))
        answer = self.answers[key][stage]
        info = {
            "model": "fake-llm",
            "prompt_version": prompt.version,
            "attempts": 1,
            "input_tokens": TOKENS[0],
            "output_tokens": TOKENS[1],
        }
        if isinstance(answer, str):
            raise LLMError(Outcome(answer), "fake failure", CallInfo(**info))
        if stage == "cases":
            answer = self._extraction(answer)
        return LLMResult(output=output_model.model_validate(answer), **info)
