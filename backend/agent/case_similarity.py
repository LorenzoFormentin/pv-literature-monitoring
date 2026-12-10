"""Versioned normalization and deterministic case similarity."""

import re
import unicodedata
from collections import Counter
from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Literal, NamedTuple, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agent.article_dedup import fingerprint
from agent.providers import LLMError

PARAMETERS = (
    "active_substance",
    "reported_term",
    "patient_age",
    "patient_sex",
    "event_onset",
    "semantic",
)
AGE_UNITS = {
    "day": Decimal(1),
    "days": Decimal(1),
    "month": Decimal("30.4375"),
    "months": Decimal("30.4375"),
    "year": Decimal("365.25"),
    "years": Decimal("365.25"),
}
SEX = {"female": "female", "male": "male"}
UNREPORTED = frozenset({"unknown", "not reported", "not stated", "n/a", "none", "unspecified"})
RULES = {
    "active_substance": "catalog-jaccard-v1",
    "reported_term": "conservative-equality-v1",
    "patient_age": "age-distance-v1",
    "patient_sex": "closed-sex-v1",
    "event_onset": "iso-date-distance-v1",
    "semantic": "positive-cosine-v1",
}


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    version: str = Field(min_length=1)
    active: bool
    retrieval: Literal["primary", "extended"]
    weights: dict[str, float] = Field(default_factory=dict)
    threshold: float | None = Field(default=None, ge=0, le=1)
    inclusive: Literal[True] = True
    minimum_count: int | None = Field(default=None, ge=1, le=len(PARAMETERS))
    minimum_coverage: float | None = Field(default=None, ge=0, le=1)
    age_tolerance_days: float | None = Field(default=None, ge=0)
    onset_tolerance_days: float | None = Field(default=None, ge=0)
    rules: dict[str, str]

    @model_validator(mode="after")
    def check_policy(self) -> Self:
        if self.rules != RULES or self.weights.keys() - set(PARAMETERS):
            raise ValueError("Unknown case comparison rule or parameter")
        if any(weight < 0 for weight in self.weights.values()):
            raise ValueError("Weights must be nonnegative")
        positive = sum(weight > 0 for weight in self.weights.values())
        if self.active and (
            self.minimum_count is None
            or self.minimum_count > positive
            or self.minimum_coverage is None
            or self.threshold is None
            or (self.weights.get("patient_age", 0) > 0 and self.age_tolerance_days is None)
            or (self.weights.get("event_onset", 0) > 0 and self.onset_tolerance_days is None)
        ):
            raise ValueError("Incomplete active case comparison policy")
        return self


def load_policy() -> Policy:
    return Policy.model_validate_json(
        Path(__file__).with_name("case_dedup_v1.json").read_text(encoding="utf-8")
    )


def text_key(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


class Substance(NamedTuple):
    state: str
    keys: frozenset[str] = frozenset()


class Catalog:
    def __init__(self, products) -> None:
        self.aliases: dict[str, set[str]] = {}
        rows = list(products)
        canonical_counts = Counter(text_key(active) for active, _, _ in rows)
        for active, brands, synonyms in rows:
            normalized = text_key(active)
            key = active if canonical_counts[normalized] > 1 else normalized
            for alias in (active, *brands, *synonyms):
                if alias_key := text_key(alias):
                    self.aliases.setdefault(alias_key, set()).add(key)
        self.version = fingerprint({key: sorted(ids) for key, ids in self.aliases.items()})

    def resolve(self, value: object) -> Substance:
        if value is None or isinstance(value, str) and not value.strip():
            return Substance("missing")
        # Only structured lists and explicit catalog entries establish the components.
        entries = value if isinstance(value, list) else [value]
        if not entries or any(not isinstance(item, str) or not item.strip() for item in entries):
            return Substance("uninterpretable")
        matches = [self.aliases.get(text_key(item), set()) for item in entries]
        if any(len(options) > 1 for options in matches):
            return Substance("ambiguous")
        if not all(matches):
            return Substance("uninterpretable")
        return Substance("resolved", frozenset().union(*matches))


def age_days(value: str) -> Decimal | None:
    match = re.fullmatch(r"([0-9]{1,6}(?:\.[0-9]{1,6})?) ([a-z]+)", value)
    if match is None or match[2] not in AGE_UNITS:
        return None
    return (Decimal(match[1]) * AGE_UNITS[match[2]]).normalize()


def onset_date(value: str) -> date | None:
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    return None


def reported_event(value: str) -> str | None:
    if value not in UNREPORTED and any(character.isalpha() for character in value):
        return value
    return None


FIELD_RULES = {
    "reported_term": reported_event,
    "patient_age": age_days,
    "patient_sex": SEX.get,
    "event_onset": onset_date,
}


def normalize(value: object, rule) -> tuple[str, object]:
    if value is None or isinstance(value, str) and not value.strip():
        return "missing", None
    normalized = rule(text_key(value)) if isinstance(value, str) else None
    return ("uninterpretable", None) if normalized is None else ("comparable", normalized)


def compare(
    policy: Policy, left: dict, right: dict, substances: tuple[Substance, Substance], cosine: float
) -> dict:
    if not -1.000001 <= cosine <= 1.000001:
        raise ValueError("Invalid cosine")
    first, second = substances
    detail = {}
    overlap = first.keys & second.keys
    substance_score = (
        len(overlap) / len(first.keys | second.keys)
        if first.state == second.state == "resolved" and first.keys and second.keys
        else None
    )
    detail["active_substance"] = {
        "states": [first.state, second.state],
        "similarity": substance_score,
        "overlap": sorted(overlap),
        "differences": sorted(first.keys ^ second.keys),
    }
    tolerances = {
        "patient_age": policy.age_tolerance_days,
        "event_onset": policy.onset_tolerance_days,
    }
    for key, rule in FIELD_RULES.items():
        tolerance = tolerances.get(key)
        a_state, a = normalize(left.get(key), rule)
        b_state, b = normalize(right.get(key), rule)
        similarity = None
        if a_state == b_state == "comparable":
            if tolerance is None:
                similarity = float(a == b)
            else:
                distance = abs(a - b).days if key == "event_onset" else abs(a - b)
                similarity = float(distance <= Decimal(str(tolerance)))
        detail[key] = {"states": [a_state, b_state], "similarity": similarity}
    detail["semantic"] = {
        "states": ["comparable", "comparable"],
        "similarity": max(0.0, min(1.0, cosine)),
        "cosine": cosine,
        "transformation": RULES["semantic"],
    }
    # Treat the JSON number's decimal spelling as the policy value. Exact ratios also
    # preserve the contribution of very small weights when larger inputs are missing.
    weights = {key: Fraction(str(policy.weights.get(key, 0))) for key in PARAMETERS}
    comparable = {
        key: weight
        for key, weight in weights.items()
        if weight and detail[key]["similarity"] is not None
    }
    denominator = sum(comparable.values())
    active = sum(weights.values())
    coverage = Fraction(denominator, active) if active else Fraction(0)
    score = None
    count = len(comparable)
    contributions = {}
    for key, parameter in detail.items():
        similarity = parameter["similarity"]
        weight = comparable.get(key)
        parameter["weight"] = policy.weights.get(key, 0)
        parameter["outcome"] = "gap"
        if similarity is not None:
            parameter["outcome"] = (
                "agreement" if similarity == 1 else "discordance" if similarity == 0 else "partial"
            )
        contribution = weight * Fraction(str(similarity)) / denominator if weight else None
        contributions[key] = contribution
        parameter["contribution"] = float(contribution) if contribution is not None else None
    if denominator:
        score = sum(value for value in contributions.values() if value is not None)
    sufficient = (
        score is not None
        and policy.minimum_count is not None
        and policy.minimum_coverage is not None
        and count >= policy.minimum_count
        and coverage >= Fraction(str(policy.minimum_coverage))
    )
    return {
        "score": float(score) if score is not None else None,
        "threshold": policy.threshold,
        "coverage": float(coverage),
        "comparable_count": count,
        "sufficient": sufficient,
        "parameters": detail,
        "matched": bool(
            sufficient and policy.threshold is not None and score >= Fraction(str(policy.threshold))
        ),
    }


def input_identity(policy: Policy, values: dict, substance: Substance, references: dict) -> dict:
    """Compare equivalent normalized inputs without hashing disabled clinical signals."""
    inputs = {}
    for key, rule in FIELD_RULES.items():
        if policy.weights.get(key, 0) > 0:
            state, value = normalize(values.get(key), rule)
            inputs[key] = [state, str(value) if value is not None else None, references.get(key)]
    if policy.weights.get("active_substance", 0) > 0:
        inputs["active_substance"] = [
            substance.state,
            sorted(substance.keys),
            references.get("active_substance"),
        ]
    return inputs


# --- Field similarity (T32, ADR 0032): information for the operator, never a decision. ---

# (similarity, fields compared, fields total)
FieldSimilarity = tuple[float | None, int | None, int]


def field_text(value: object) -> str | None:
    """The text embedded for one field value; None when the field is empty."""
    if isinstance(value, str):
        return " ".join(value.split()) or None
    if isinstance(value, list):
        items = sorted({" ".join(item.split()) for item in value if isinstance(item, str)} - {""})
        return ", ".join(items) or None
    return None if value is None else " ".join(str(value).split()) or None


def _cosine(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norms = sum(a * a for a in left) ** 0.5 * sum(b * b for b in right) ** 0.5
    if not norms:
        raise ValueError("Zero vector")
    return dot / norms


def field_similarities(
    pairs: dict[int, tuple[dict, dict]], keys: list[str], embeddings
) -> dict[int, FieldSimilarity]:
    """Equal weight for every active field: one cosine per field filled in both cases, then the
    simple mean. Identical texts count 1 without a call; negative cosines count 0. All texts go
    in one `embed` call; if it fails, every pair is "not computed" (compared None), never 0."""
    texts = {}
    compared = {}
    for key, (left, right) in pairs.items():
        both = [(field_text(left.get(f)), field_text(right.get(f))) for f in keys]
        compared[key] = [(a, b) for a, b in both if a and b]
        texts.update({t: None for a, b in compared[key] if a != b for t in (a, b)})
    vectors: dict[str, list[float]] = {}
    failed = False
    if texts:
        try:
            result = embeddings.embed(list(texts))
            if len(result.vectors) != len(texts):
                raise ValueError("Wrong number of vectors")
            vectors = dict(zip(texts, result.vectors, strict=True))
        except (LLMError, ValueError):
            failed = True
    results: dict[int, FieldSimilarity] = {}
    for key, fields in compared.items():
        if not fields:
            results[key] = (None, 0, len(keys))
            continue
        try:
            if failed and any(a != b for a, b in fields):
                raise ValueError("Not computed")
            cosines = [
                1.0 if a == b else max(0.0, _cosine(vectors[a], vectors[b])) for a, b in fields
            ]
        except ValueError:
            results[key] = (None, None, len(keys))
            continue
        results[key] = (min(1.0, sum(cosines) / len(cosines)), len(fields), len(keys))
    return results
