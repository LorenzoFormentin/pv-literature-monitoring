"""The plan 11 metrics (ADR 0030): screening, extracted fields, deduplication, time and tokens.

Accuracy metrics need a golden set. On the synthetic set they are a "synthetic baseline", never a
calibration. On a real search without an annotated golden set only `operational` is reported.
A call that failed is "not judged" (ADR 0012): it is counted apart, never as a negative.
"""

from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Article,
    AuditEvent,
    Case,
    CaseDuplicateCandidate,
    CaseField,
    CaseSchema,
    DuplicateCandidate,
    ScreeningResult,
    SearchRun,
)
from evaluation.golden import GoldenCase, GoldenSet, normalize

POSITIVE = "relevant"
NOT_JUDGED = "not_judged"
MISSING = "missing"
LLM_ACTIONS = (
    "article.screened",
    "article.screening_failed",
    "article.extracted",
    "article.extraction_failed",
)


def ratio(numerator: int, denominator: int) -> float | None:
    return float(Fraction(numerator, denominator)) if denominator else None


@dataclass
class Prediction:
    """What the system did with one golden article."""

    decision: str  # a screening decision, "discarded", "not_judged" or "missing"
    cases: list[dict[str, str | None]] = field(default_factory=list)
    case_ids: list[int] = field(default_factory=list)


# --- Screening ---


def screening(golden: GoldenSet, predicted: dict[str, Prediction]) -> dict:
    """Sensitivity first (plan 11). Positive = relevant; a pre-filter discard is a negative
    prediction; not judged and missing articles are counted apart, by their true class."""
    counts = Counter()
    for article in golden.articles:
        decision = predicted.get(article.key, Prediction(MISSING)).decision
        truth = "positive" if article.relevant else "negative"
        if decision in (NOT_JUDGED, MISSING):
            counts[f"{decision}_{truth}"] += 1
            continue
        hit = decision == POSITIVE
        counts[
            {(True, True): "tp", (True, False): "fn", (False, True): "fp"}.get(
                (article.relevant, hit), "tn"
            )
        ] += 1
    safety = Counter()
    for article in golden.articles:
        decision = predicted.get(article.key, Prediction(MISSING)).decision
        said = decision == "safety_information"
        if said or article.safety_information:
            safety["tp" if said and article.safety_information else "fp" if said else "fn"] += 1
    keys = ("tp", "fp", "fn", "tn")
    keys += tuple(f"{a}_{b}" for a in (NOT_JUDGED, MISSING) for b in ("positive", "negative"))
    return {
        **{key: counts[key] for key in keys},
        "sensitivity": ratio(counts["tp"], counts["tp"] + counts["fn"]),
        "precision": ratio(counts["tp"], counts["tp"] + counts["fp"]),
        "safety_information": {key: safety[key] for key in ("tp", "fp", "fn")},
    }


# --- Cases and fields ---


def _agreement(truth: dict[str, str | None], predicted: dict[str, str | None]) -> int:
    return sum(
        1
        for key, value in truth.items()
        if normalize(value) is not None and normalize(value) == normalize(predicted.get(key))
    )


def align(
    truth: list[GoldenCase], predicted: list[dict[str, str | None]]
) -> list[tuple[int | None, int | None]]:
    """Pairs (truth index, predicted index), deterministic: the pair agreeing on the most fields
    first, ties by position. Unpaired ones are missed (truth only) or spurious (predicted only)."""
    scores = sorted(
        (
            (-_agreement(case.fields, answer), t, p)
            for t, case in enumerate(truth)
            for p, answer in enumerate(predicted)
        )
    )
    used_t, used_p, pairs = set(), set(), []
    for _, t, p in scores:
        if t not in used_t and p not in used_p:
            used_t.add(t)
            used_p.add(p)
            pairs.append((t, p))
    pairs += [(t, None) for t in range(len(truth)) if t not in used_t]
    pairs += [(None, p) for p in range(len(predicted)) if p not in used_p]
    return sorted(pairs, key=lambda pair: (pair[0] is None, pair[0] or 0, pair[1] or 0))


def fields(golden: GoldenSet, predicted: dict[str, Prediction]) -> dict:
    """Case counts and, on the aligned cases, per-field outcomes. Accuracy leaves out the fields
    both sides leave empty; a value where the article reports none is a false fill."""
    cases = Counter()
    per_field: dict[str, Counter] = {}
    for article in golden.articles:
        answer = predicted.get(article.key, Prediction(MISSING))
        cases["truth"] += len(article.cases)
        cases["predicted"] += len(answer.cases)
        cases["articles_with_right_count"] += len(article.cases) == len(answer.cases)
        for t, p in align(article.cases, answer.cases):
            if p is None:
                cases["missed"] += 1
                continue
            if t is None:
                cases["spurious"] += 1
                continue
            cases["matched"] += 1
            truth_fields = article.cases[t].fields
            for key, value in truth_fields.items():
                expected, got = normalize(value), normalize(answer.cases[p].get(key))
                outcome = (
                    "both_empty"
                    if expected is None and got is None
                    else "false_fill"
                    if expected is None
                    else "omission"
                    if got is None
                    else "correct"
                    if expected == got
                    else "wrong"
                )
                per_field.setdefault(key, Counter())[outcome] += 1
    result = {}
    for key, counter in sorted(per_field.items()):
        judged = sum(counter[o] for o in ("correct", "wrong", "false_fill", "omission"))
        result[key] = {
            **{o: counter[o] for o in ("correct", "wrong", "false_fill", "omission", "both_empty")},
            "accuracy": ratio(counter["correct"], judged),
        }
    return {
        "cases": {
            k: cases[k]
            for k in (
                "truth",
                "predicted",
                "matched",
                "missed",
                "spurious",
                "articles_with_right_count",
            )
        },
        "fields": result,
    }


# --- Deduplication ---


def pairs(truth: set[frozenset], predicted: set[frozenset]) -> dict:
    tp = len(truth & predicted)
    return {
        "tp": tp,
        "fp": len(predicted - truth),
        "fn": len(truth - predicted),
        "precision": ratio(tp, len(predicted)),
        "recall": ratio(tp, len(truth)),
    }


def golden_pairs(golden: GoldenSet, level: str) -> set[frozenset]:
    return {frozenset((p.first, p.second)) for p in golden.duplicates if p.level == level}


def case_keys_to_ids(golden: GoldenSet, predicted: dict[str, Prediction]) -> dict[str, int]:
    """Golden case key -> the system case it is aligned with (see `align`)."""
    mapping = {}
    for article in golden.articles:
        answer = predicted.get(article.key, Prediction(MISSING))
        for t, p in align(article.cases, answer.cases):
            if t is not None and p is not None:
                mapping[article.cases[t].key] = answer.case_ids[p]
    return mapping


def deduplication(
    db: Session, golden: GoldenSet, articles: dict[str, int], predicted: dict[str, Prediction]
) -> dict:
    """Pair precision and recall inside the golden set, for articles and for cases. A known
    duplicate case the system did not extract counts as missed."""
    by_id = {article_id: key for key, article_id in articles.items()}
    found = {
        frozenset((by_id[low], by_id[high]))
        for low, high in db.execute(
            select(DuplicateCandidate.article_low_id, DuplicateCandidate.article_high_id).where(
                DuplicateCandidate.article_low_id.in_(by_id),
                DuplicateCandidate.article_high_id.in_(by_id),
            )
        )
    }
    case_ids = case_keys_to_ids(golden, predicted)
    by_case = {case_id: key for key, case_id in case_ids.items()}
    found_cases = {
        frozenset((by_case[low], by_case[high]))
        for low, high in db.execute(
            select(CaseDuplicateCandidate.case_low_id, CaseDuplicateCandidate.case_high_id).where(
                CaseDuplicateCandidate.case_low_id.in_(by_case),
                CaseDuplicateCandidate.case_high_id.in_(by_case),
            )
        )
    }
    return {
        "articles": pairs(golden_pairs(golden, "article"), found),
        "cases": pairs(golden_pairs(golden, "case"), found_cases),
    }


# --- What the system did, read from the database ---


def predictions(db: Session, articles: dict[str, int]) -> dict[str, Prediction]:
    """Golden key -> what the system decided, from the latest judgement and the AI values (the
    system's output, not the operator's corrections)."""
    result = {}
    keys = dict(db.execute(select(CaseSchema.id, CaseSchema.field_key)).all())
    for key, article_id in articles.items():
        article = db.get(Article, article_id)
        if article is None:
            result[key] = Prediction(MISSING)
            continue
        judged = db.scalar(
            select(ScreeningResult.decision)
            .where(ScreeningResult.article_id == article_id)
            .order_by(ScreeningResult.id.desc())
            .limit(1)
        )
        decision = judged or {
            "discarded": "discarded",
            "selected": NOT_JUDGED,
            "screening_failed": NOT_JUDGED,
        }.get(article.status, MISSING)
        cases, case_ids = [], []
        for case in db.scalars(select(Case).where(Case.article_id == article_id).order_by(Case.id)):
            values = {
                keys[row.field_id]: None if row.ai_value is None else str(row.ai_value)
                for row in db.scalars(select(CaseField).where(CaseField.case_id == case.id))
            }
            cases.append(values)
            case_ids.append(case.id)
        result[key] = Prediction(decision, cases, case_ids)
    return result


def _summary(values: list[int]) -> dict:
    if not values:
        return {"count": 0}
    return {
        "count": len(values),
        "total": sum(values),
        "median": median(values),
        "max": max(values),
    }


def operational(db: Session, run_ids: list[int]) -> dict:
    """Counts, outcomes, times and tokens of real searches, from the database and the audit trail.
    No article text, title or field value: safe to paste in a report."""
    runs = db.scalars(select(SearchRun).where(SearchRun.id.in_(run_ids))).all()
    statuses = Counter(db.scalars(select(Article.status).where(Article.search_run_id.in_(run_ids))))
    events = db.execute(
        select(AuditEvent.action, AuditEvent.article_id, AuditEvent.agent_details).where(
            AuditEvent.search_run_id.in_(run_ids), AuditEvent.action.in_(LLM_ACTIONS)
        )
    ).all()
    outcomes = Counter()
    per_article: dict[int, Counter] = {}
    calls_without_tokens = 0
    for action, article_id, details in events:
        details = details or {}
        outcomes[f"{action}:{details.get('outcome', 'unknown')}"] += 1
        spent = per_article.setdefault(article_id, Counter())
        spent["duration_ms"] += details.get("duration_ms") or 0
        if details.get("outcome") == "too_long":
            continue  # nothing was sent
        if details.get("input_tokens") is None:
            calls_without_tokens += 1
        spent["input_tokens"] += details.get("input_tokens") or 0
        spent["output_tokens"] += details.get("output_tokens") or 0
    return {
        "runs": [
            {
                "id": run.id,
                "outcome": run.outcome,
                "minutes": round((run.finished_at - run.started_at).total_seconds() / 60, 1)
                if run.finished_at
                else None,
                "counts": run.counts,
            }
            for run in runs
        ],
        "articles_by_status": dict(sorted(statuses.items())),
        "model_calls_by_outcome": dict(sorted(outcomes.items())),
        "too_long": sum(n for key, n in outcomes.items() if key.endswith(":too_long")),
        "calls_without_tokens": calls_without_tokens,
        "per_article_model_ms": _summary([c["duration_ms"] for c in per_article.values()]),
        "per_article_input_tokens": _summary([c["input_tokens"] for c in per_article.values()]),
        "per_article_output_tokens": _summary([c["output_tokens"] for c in per_article.values()]),
    }


def evaluate(db: Session, golden: GoldenSet, articles: dict[str, int], label: str) -> dict:
    """All accuracy metrics of one golden set. `label` must say what the numbers are."""
    predicted = predictions(db, articles)
    return {
        "label": label,
        "articles": len(golden.articles),
        "screening": screening(golden, predicted),
        "extraction": fields(golden, predicted),
        "deduplication": deduplication(db, golden, articles, predicted),
    }


def article_map(golden: GoldenSet) -> dict[str, int]:
    """Key -> article id of a real golden set."""
    return {a.key: a.article_id for a in golden.articles if a.article_id is not None}
