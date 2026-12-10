"""Fill a new, separate local stack with the invented demo data (T33, ADR 0033).

    docker compose ... exec backend python -m demo.load --confirm-demo-stack

What the agent does runs through the real code with local stand-ins (`demo.local`): discovery,
the per-article graph (fetch, text, article duplicates, pre-filter, screening, extraction, pauses),
the closing of the search and the Qdrant indexing. What the operator does goes through the HTTP
API, signed in like the UI. Case pairs are written with `case_dedup.persist`, as T22 detection
would, because the case policy stays inactive. Every audit event comes from these paths; the
script writes none itself.

It refuses to run on a database that already holds searches, articles or cases, or where the
Azure key is set. A marker in `app_settings` makes a second run do nothing. To start again, wipe
the stack with infra/scripts/reset.sh.
"""

import argparse
import math
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import func, select

from agent.article_dedup import fingerprint, save_candidate
from agent.case_dedup import new_pair_similarities, persist, snapshot
from agent.case_schema import load_fields
from agent.case_similarity import compare, input_identity, load_policy
from agent.deps import Deps
from agent.discover import discover_source, window_start
from agent.graph import process_article
from agent.indexing import case_document_values, process_next
from agent.search import finish_search
from app.config import Settings
from app.db import get_session
from app.models import (
    AppSetting,
    Article,
    Case,
    CaseDuplicateCandidate,
    DuplicateCandidate,
    IndexingJob,
    Product,
    SearchRun,
)
from app.notification_work import ACTIVATION
from app.qdrant_client import QdrantClient
from app.scraper_client import SourceRef
from app.search_runs import create_run
from demo.data import (
    APPROVED,
    ARTICLE_DECISIONS,
    ARTICLE_SIMILARITY,
    ARTICLES,
    BASE,
    CASE_PAIRS,
    DRAFTS,
    PRODUCTS,
    REJECTED,
    RUNS,
    SOURCE,
)
from demo.local import SPACE, DemoEmbeddings, DemoLLM, DemoOcr, DemoScraper

MARKER = "demo_data_v1"


class Refused(Exception):
    """The script stops: the message says why and what to do."""


def check_ready(db) -> str | None:  # noqa: ANN001
    """The state of an earlier load ("loading", "complete"), or None if the stack is new and ready.
    Raises Refused if this is not a stack the demo may fill."""
    marker = db.get(AppSetting, MARKER)
    if marker is not None:
        return marker.value["state"]
    for model, label in ((SearchRun, "search runs"), (Article, "articles"), (Case, "cases")):
        if db.scalar(select(func.count()).select_from(model)):
            raise Refused(
                f"The database already holds {label}: the demo fills only a new, separate stack."
            )
    registered = {name.casefold() for name in db.scalars(select(Product.active_ingredient))}
    if missing := [name for name in PRODUCTS if name not in registered]:
        raise Refused(f"Active substances missing ({', '.join(missing)}): run seed.sh first.")
    activation = db.get(AppSetting, ACTIVATION)
    if activation is None or not activation.value.get("active"):
        raise Refused("Notifications are not active: run app.activate_notifications first.")
    return None


def _ok(response: httpx.Response, *expected: int) -> dict:
    if response.status_code not in (expected or (200, 201)):
        detail = response.json().get("detail") if response.content else None
        code = detail.get("code") if isinstance(detail, dict) else None
        # Only the status and the error code: a body can hold case field values.
        raise Refused(
            f"{response.request.method} {response.request.url.path}: HTTP {response.status_code}"
            + (f" ({code})" if code else "")
        )
    return response.json() if response.content else {}


def _headers() -> dict[str, str]:
    return {"Idempotency-Key": f"demo-{uuid4().hex}"}


def _search(session, storage: Path, llm: DemoLLM, source: dict, number: int, now: datetime):  # noqa: ANN001
    """One demo search: the real discovery, graph and closing, then its dates moved back."""
    days, trigger = RUNS[number]
    started = now - timedelta(days=days, minutes=10)  # ends 5 minutes later, never ahead
    articles = [article for article in ARTICLES if article.run == number]
    deps = Deps(
        session,
        DemoScraper(storage, articles, started.year),
        DemoOcr(),
        storage,
        llm,
        screening_enabled=True,
        extraction_enabled=True,
        indexing_enabled=False,  # this script indexes, with the local embeddings
        clinical_review_enabled=True,
    )
    with session() as db:
        run = create_run(db, trigger, "user" if trigger == "manual" else None)
        run.source_ids = [source["id"]]
        start = window_start(db, now.date())
        db.commit()
        run_id = run.id
    ref = SourceRef(id=source["id"], url=source["url"], adapter="")
    new = discover_source(deps, ref, run_id, trigger, start)
    with session() as db:
        # shortcut: day zero is the day of discovery (ADR 0015), so the articles are moved back to
        # the day of their run; their audit events keep the real time of the load.
        for position, article_id in enumerate(sorted(new)):
            article = db.get_one(Article, article_id)
            article.discovered_at = started + timedelta(minutes=1 + position)
        db.commit()
    for article_id in sorted(new):
        process_article(deps, article_id, run_id, new[article_id] or None)
    finish_search(deps, run_id)
    with session() as db:
        run = db.get_one(SearchRun, run_id)
        run.started_at, run.finished_at = started, started + timedelta(minutes=5)
        db.commit()
        return {
            url.removeprefix(BASE): article_id
            for article_id, url in db.execute(
                select(Article.id, Article.url).where(Article.id.in_(new))
            )
        }


def _cosine(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norms = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return dot / norms if norms else 0.0


def _write_pair(
    session,  # noqa: ANN001
    origin_id: int,
    peer_id: int,
    dimensions: int,
    invented: float | None,
) -> None:
    """A T22 pair with its immutable evidence, as process_comparison writes a match."""
    policy = load_policy()  # the shipped policy, inactive and unchanged
    policy_hash = fingerprint(policy.model_dump())
    similarity = new_pair_similarities(
        session, origin_id, [peer_id], DemoEmbeddings(dimensions)
    ).get(peer_id)
    if invented is not None:
        with session() as db:
            total = len(load_fields(db).fields)
        similarity = (invented, total, total)
    started = datetime.now(UTC)
    with session() as db:
        cases, catalog = snapshot(db, origin_id)
    low, high = (cases[key] for key in sorted((origin_id, peer_id)))
    resolved = [catalog.resolve(case.values.get("active_substance")) for case in (low, high)]
    texts = [
        case_document_values(case.case_id, case.article_id, case.status, case.values)[0]
        for case in (low, high)
    ]
    # The cosine Qdrant would give for the two indexed case documents.
    cosine = _cosine(*DemoEmbeddings(dimensions).embed(texts).vectors)
    details = {
        **compare(policy, low.values, high.values, tuple(resolved), cosine),
        "policy": policy.model_dump(),
        "catalog_version": catalog.version,
        "input_fingerprints": [
            fingerprint(input_identity(policy, case.values, substance, case.references))
            for case, substance in zip((low, high), resolved, strict=True)
        ],
        "profiles": [low.profile, high.profile],
        "inputs": [
            {"case_id": case.case_id, "article_id": case.article_id, "search_run_id": case.run_id}
            for case in (low, high)
        ],
        "references": [low.references, high.references],
        "policy_hash": policy_hash,
        "snapshot_started_at": started.isoformat(),
        "case_statuses": {str(case.case_id): case.status for case in (low, high)},
    }
    origin, peer = cases[origin_id], cases[peer_id]
    with session() as db:
        db.execute(
            select(Case.id)
            .where(Case.id.in_((origin_id, peer_id)))
            .order_by(Case.id)
            .with_for_update(key_share=True)
        ).all()
        persist(db, origin, peer, origin.run_id, details, policy_hash, catalog.version, similarity)
        db.commit()


def _decide(client: httpx.Client, level: str, candidate_id: int, outcome: str) -> None:
    url = f"/duplicates/{level}/{candidate_id}"
    version = _ok(client.get(url))["review_version"]
    _ok(
        client.post(
            f"{url}/decisions",
            headers=_headers(),
            json={
                "outcome": outcome,
                "review_version": version,
                "justification": "Demo: not the same patient and event.",
            },
        )
    )


def _version(client: httpx.Client, case_id: int) -> int:
    return _ok(client.get(f"/cases/{case_id}/draft"))["version"]


def _approve(client: httpx.Client, case_id: int, justification: str) -> bool:
    """Approve as the UI does: the first request returns the coverage to confirm. False if the
    stack does not allow approval (SYNTHETIC_CLINICAL_APPROVAL_ENABLED is not true)."""
    url, headers = f"/cases/{case_id}/approve", _headers()
    body = {
        "expected_version": _version(client, case_id),
        "justification": justification,
        "attested": True,
    }
    response = client.post(url, headers=headers, json=body)
    if response.status_code == 403:
        return False
    body["coverage_token"] = _ok(response, 409)["detail"]["coverage_token"]
    _ok(client.post(url, headers=headers, json=body))
    return True


def load(
    session,  # noqa: ANN001
    user: httpx.Client,
    admin: httpx.Client,
    storage: Path,
    qdrant: QdrantClient,
    dimensions: int,
) -> dict | None:
    """Load everything once. None if it was already loaded; otherwise what was done."""
    with session() as db:
        state = check_ready(db)
        if state == "complete":
            return None
        if state is not None:
            raise Refused("An earlier load stopped half way: reset the stack and load again.")
        db.add(AppSetting(key=MARKER, value={"state": "loading"}))
        db.commit()

    source = _ok(admin.post("/sources", json=SOURCE))
    now = datetime.now(UTC)
    discovered = {
        a.key: (now - timedelta(days=RUNS[a.run][0], minutes=10)).date() for a in ARTICLES
    }
    with session() as db:
        fields = [(f.key, f.definition.derived_from) for f in load_fields(db).fields]
    llm = DemoLLM(ARTICLES, fields, discovered)
    articles: dict[str, int] = {}
    for number in range(len(RUNS)):
        articles |= _search(session, storage, llm, source, number, now)
    with session() as db:
        cases = {}
        for article in ARTICLES:
            ids = db.scalars(
                select(Case.id).where(Case.article_id == articles[article.key]).order_by(Case.id)
            ).all()
            if len(ids) != len(article.cases):
                raise Refused(
                    f"Article {article.key}: {len(ids)} cases instead of {len(article.cases)}."
                )
            cases |= {case.key: case_id for case, case_id in zip(article.cases, ids, strict=True)}
        article_pairs = {
            keys: db.scalar(
                select(DuplicateCandidate.id).where(
                    DuplicateCandidate.article_low_id == min(articles[k] for k in keys),
                    DuplicateCandidate.article_high_id == max(articles[k] for k in keys),
                )
            )
            for keys in ARTICLE_SIMILARITY
        }
    with session() as db:
        for keys, score in ARTICLE_SIMILARITY.items():
            pair = db.get_one(DuplicateCandidate, article_pairs[keys])
            origin = pair.origin_article_id
            peer = pair.article_high_id if origin == pair.article_low_id else pair.article_low_id
            evidence = {
                "origin_article_id": origin,
                "score": score,
                "recorded_at": datetime.now(UTC).isoformat(),
            }
            save_candidate(db, origin, peer, pair.search_run_id, {"semantic:demo": evidence})
        db.commit()

    # The operator, through the API: an article pair decided, drafts, a rejection, an approval.
    for keys, outcome in ARTICLE_DECISIONS.items():
        _decide(user, "article", article_pairs[keys], outcome)
    for key, edit in DRAFTS.items():
        _ok(
            user.patch(
                f"/cases/{cases[key]}/draft",
                headers=_headers(),
                json={"expected_version": _version(user, cases[key]), **edit},
            )
        )
    for key, reason in REJECTED.items():
        _ok(
            user.post(
                f"/cases/{cases[key]}/reject",
                headers=_headers(),
                json={"expected_version": _version(user, cases[key]), "reason": reason},
            )
        )
    approved = all(_approve(user, cases[key], text) for key, text in APPROVED.items())

    # Indexing with the local embeddings, so the case pairs have verified vector profiles.
    embeddings = DemoEmbeddings(dimensions)
    while process_next(session, embeddings, qdrant, SPACE, SPACE):
        pass
    with session() as db:
        pending = db.scalar(
            select(func.count())
            .select_from(IndexingJob)
            .where(IndexingJob.completed_at.is_(None), IndexingJob.case_id.is_not(None))
        )
    if pending:
        raise Refused(f"{pending} cases could not be indexed: is Qdrant up?")

    for pair in CASE_PAIRS:
        _write_pair(
            session, cases[pair["origin"]], cases[pair["peer"]], dimensions, pair["invented"]
        )
    with session() as db:
        for pair in CASE_PAIRS:
            if pair["decision"]:
                low, high = sorted((cases[pair["origin"]], cases[pair["peer"]]))
                candidate = db.scalar(
                    select(CaseDuplicateCandidate.id).where(
                        CaseDuplicateCandidate.case_low_id == low,
                        CaseDuplicateCandidate.case_high_id == high,
                    )
                )
                _decide(user, "case", candidate, pair["decision"])

    with session() as db:
        db.get_one(AppSetting, MARKER).value = {"state": "complete", "source_id": source["id"]}
        db.commit()
    return {"articles": len(articles), "cases": len(cases), "approved": approved}


def _client(base: str, role: str) -> httpx.Client:
    client = httpx.Client(base_url=base, timeout=60, headers={"Content-Type": "application/json"})
    passphrase = os.environ.get("DEMO_PASSPHRASE", "")
    _ok(client.post("/auth/login", json={"passphrase": passphrase, "role": role}))
    return client


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--confirm-demo-stack",
        action="store_true",
        help="confirm this is a separate demo stack (infra/README.md, T33)",
    )
    parser.add_argument("--api", default="http://127.0.0.1:8000", help="backend address")
    args = parser.parse_args(argv)
    try:
        if not args.confirm_demo_stack:
            raise Refused("Add --confirm-demo-stack: the demo fills only a separate stack.")
        settings = Settings()
        if settings.azure_openai_api_key.get_secret_value():
            raise Refused("An Azure key is set: the demo stack must not reach any real service.")
        admin, user = _client(args.api, "superadmin"), _client(args.api, "user")
        try:
            done = load(
                get_session,
                user,
                admin,
                settings.storage_path,
                QdrantClient(settings.qdrant_url, settings.embedding_dimensions),
                settings.embedding_dimensions,
            )
        finally:
            admin.close()
            user.close()
    except Refused as error:
        print(f"Demo data not loaded: {error}", file=sys.stderr)
        return 1
    if done is None:
        print("Demo data already loaded: nothing to do (reset.sh to start again).")
        return 0
    print(f"Demo data loaded: {done['articles']} articles, {done['cases']} cases.")
    if not done["approved"]:
        print(
            "No case was approved: set SYNTHETIC_CLINICAL_APPROVAL_ENABLED=true in the demo env "
            "file only, then reset and load again to show an approved case with its Word report."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
