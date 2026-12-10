"""Proposals of dedup thresholds from a local golden set (ADR 0030). Proposes, never applies.

    python -m evaluation.calibrate articles <golden.json> [--recall 1.0]
    python -m evaluation.calibrate cases <golden.json> [--policy <candidate.json>] [--recall 1.0]

`articles` scores every pair of golden articles with the shipped comparison of ADR 0020 (each
composition apart). `cases` scores every pair of aligned golden cases with the T22 comparison
(ADR 0021) under the shipped policy or a candidate file a person wrote. The output is a table of
precision and recall per threshold and the highest threshold that keeps the asked recall
(sensitivity first, plan 11). Nothing is written: `article_dedup_v1.json` and
`case_dedup_v1.json` change only by a reviewed commit (T28b).
"""

import argparse
import json
import sys
from itertools import combinations
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from agent.article_dedup import Policy, Thresholds
from agent.article_similarity import compare_vectors, verified_profile
from agent.case_dedup import PROFILE_SPACE, snapshot
from agent.case_similarity import Policy as CasePolicy
from agent.case_similarity import compare
from agent.case_similarity import load_policy as load_case_policy
from app.models import IndexingJob
from app.qdrant_client import QdrantClient, QdrantError
from evaluation import metrics
from evaluation.golden import GoldenSet, load

# Every score passes: the shipped comparison returns all of them, and no candidate is saved.
EVERY_SCORE = Policy(
    version="calibration-only",
    thresholds=Thresholds(title_abstract_both=-1.0, mixed=-1.0, title_both=-1.0),
)


def threshold_table(scored: list[tuple[float, bool]]) -> list[dict]:
    """For each distinct score taken as the threshold (inclusive): what would match."""
    positives = sum(dup for _, dup in scored)
    table = []
    for threshold in sorted({score for score, _ in scored}, reverse=True):
        found = [dup for score, dup in scored if score >= threshold]
        tp = sum(found)
        table.append(
            {
                "threshold": threshold,
                "tp": tp,
                "fp": len(found) - tp,
                "fn": positives - tp,
                "precision": metrics.ratio(tp, len(found)),
                "recall": metrics.ratio(tp, positives),
            }
        )
    return table


def propose(table: list[dict], recall: float) -> dict | None:
    """The highest threshold whose recall reaches the target; None without known duplicates."""
    for row in table:  # highest threshold first
        if row["recall"] is not None and row["recall"] >= recall:
            return row
    return None


def article_scores(
    db: Session, qdrant: QdrantClient, golden: GoldenSet
) -> tuple[dict[str, list[tuple[float, bool]]], list[str]]:
    """Composition -> (cosine, known duplicate) for every pair of indexed golden articles."""
    ids = metrics.article_map(golden)
    keys = {article_id: key for key, article_id in ids.items()}
    truth = metrics.golden_pairs(golden, "article")
    profiles = {
        article_id: profile
        for article_id, profile in db.execute(
            select(IndexingJob.article_id, IndexingJob.vector_profile).where(
                IndexingJob.article_id.in_(keys), IndexingJob.completed_at.is_not(None)
            )
        )
        if verified_profile(profile)
    }
    problems = [f"article {keys[i]}: no verified vector" for i in sorted(keys.keys() - profiles)]
    scored: dict[str, list[tuple[float, bool]]] = {}
    ordered = sorted(profiles)
    for position, article_id in enumerate(ordered):
        targets = {other: profiles[other] for other in ordered[position + 1 :]}
        if not targets:
            continue
        matches, anomalies = compare_vectors(
            qdrant, EVERY_SCORE, article_id, profiles[article_id], targets
        )
        problems += [f"article {keys[article_id]}: {a}" for a in sorted(anomalies)]
        for other, match in matches.items():
            pair = frozenset((keys[article_id], keys[other]))
            scored.setdefault(match["composition"], []).append((match["score"], pair in truth))
    return scored, problems


def case_scores(
    db: Session, qdrant: QdrantClient, golden: GoldenSet, policy: CasePolicy
) -> tuple[list[tuple[float, bool]], dict, list[str]]:
    """(weighted score, known duplicate) for every pair of golden cases aligned with a system
    case, under `policy`. Pairs without a score or with too little coverage are only counted."""
    predicted = metrics.predictions(db, metrics.article_map(golden))
    case_ids = metrics.case_keys_to_ids(golden, predicted)
    keys = {case_id: key for key, case_id in case_ids.items()}
    truth = metrics.golden_pairs(golden, "case")
    if not keys:
        return [], {}, ["no golden case is aligned with a system case"]
    cases, catalog = snapshot(db, min(keys))
    problems, counts, scored = [], {"unscorable": 0, "insufficient": 0, "not_compared": 0}, []
    usable = {}
    for case_id in sorted(keys):
        case = cases.get(case_id)
        reason = "not_in_snapshot" if case is None else case.verify(qdrant.dimensions)
        if reason:
            problems.append(f"case {keys[case_id]}: {reason}")
        else:
            usable[case_id] = case
    if len(usable) < 2:
        return scored, counts, problems
    try:
        with qdrant.reader("cases") as reader:
            vectors = {i: reader.vector(i, c.profile["revision"]) for i, c in usable.items()}
            for low, high in combinations(sorted(usable), 2):
                left, right = usable[low], usable[high]
                if any(left.profile[n] != right.profile[n] for n in PROFILE_SPACE):
                    counts["not_compared"] += 1
                    continue
                cosines, anomalies = reader.scores(
                    low, vectors[low], {high: right.profile["revision"]}
                )
                if anomalies or high not in cosines:
                    counts["not_compared"] += 1
                    continue
                details = compare(
                    policy,
                    left.values,
                    right.values,
                    tuple(catalog.resolve(c.values.get("active_substance")) for c in (left, right)),
                    cosines[high],
                )
                if details["score"] is None:
                    counts["unscorable"] += 1
                elif not details["sufficient"]:
                    counts["insufficient"] += 1
                else:
                    scored.append((details["score"], frozenset((keys[low], keys[high])) in truth))
    except QdrantError as error:
        problems.append(f"qdrant: {error}")
    return scored, counts, problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evaluation.calibrate")
    parser.add_argument("level", choices=("articles", "cases"))
    parser.add_argument("golden", type=Path)
    parser.add_argument("--policy", type=Path, help="candidate case policy (JSON), not applied")
    parser.add_argument("--recall", type=float, default=1.0)
    args = parser.parse_args(argv)

    from app.config import Settings
    from app.db import session_factory

    settings = Settings()
    golden = load(args.golden)
    if golden.synthetic:
        print("note: synthetic set, the numbers are a synthetic baseline", file=sys.stderr)
    qdrant = QdrantClient(settings.qdrant_url, settings.embedding_dimensions)
    with session_factory()() as db:
        try:
            if args.level == "articles":
                scored, problems = article_scores(db, qdrant, golden)
                result = {
                    mode: {
                        "table": threshold_table(rows),
                        "proposal": propose(threshold_table(rows), args.recall),
                    }
                    for mode, rows in sorted(scored.items())
                }
            else:
                policy = (
                    CasePolicy.model_validate_json(args.policy.read_bytes())
                    if args.policy
                    else load_case_policy()
                )
                rows, counts, problems = case_scores(db, qdrant, golden, policy)
                table = threshold_table(rows)
                result = {
                    "policy": policy.version,
                    "counts": counts,
                    "table": table,
                    "proposal": propose(table, args.recall),
                }
        finally:
            db.rollback()  # read only
    print(
        json.dumps(
            {
                "applied": False,  # a proposal: the configuration files are unchanged
                "recall_target": args.recall,
                "result": result,
                "problems": problems,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
