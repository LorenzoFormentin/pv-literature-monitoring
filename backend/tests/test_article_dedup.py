import json

import httpx
import pytest

from agent.article_dedup import Policy, Thresholds, load_policy
from agent.article_similarity import BATCH_SIZE, compare_vectors, verified_profile
from app.article_keys_v1 import doi_key, sha256_key, title_key
from app.qdrant_client import QdrantClient


def cosine_collection() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "status": "ok",
            "result": {
                "config": {
                    "params": {
                        "vectors": {"size": 2, "distance": "Cosine"},
                    }
                }
            },
        },
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  DOI: 10.1234/Ab.C;X  ", "10.1234/ab.c;x"),
        ("https://dx.doi.org/10.1234/A%3FB%2520?x#y", "10.1234/a?b%20"),
        ("https://DOI.ORG/10.1234/Ab%2FC", "10.1234/ab/c"),
        ("10.1234/a%20", "10.1234/a%20"),
        ("https://doi.org/10.1234/a%FF", None),
        ("https://doi.org.evil.invalid/10.1234/a", None),
        ("https://doi.org/10.1234/a%XX", None),
        ("10.1234/a b", None),
        ("10.1234/", None),
        ("", None),
        (None, None),
    ],
)
def test_doi(raw: str | None, expected: str | None) -> None:
    assert doi_key(raw) == expected


def test_title_and_digest() -> None:
    assert title_key("  IL-6,  CAFE\u0301\t2 ") == title_key("il 6 caf\u00e9 2")
    assert title_key("IL6") != title_key("IL 6")
    assert title_key("cafe") != title_key("caf\u00e9")
    assert title_key(" . -- \t ") is title_key(None) is None
    assert sha256_key("AF" * 32) == "af" * 32
    assert sha256_key("a" * 63) is sha256_key("z" * 64) is sha256_key(None) is None
    assert not load_policy().active


@pytest.mark.parametrize(
    ("left", "right", "mode"),
    [
        ("title_abstract", "title_abstract", "title_abstract_both"),
        ("title", "title_abstract", "mixed"),
        ("title", "title", "title_both"),
    ],
)
@pytest.mark.parametrize("score", [0.49, 0.5, 0.51])
def test_semantic_modes_and_inclusive_threshold(left: str, right: str, mode: str, score: float):
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/collections/articles":
            return cosine_collection()
        if request.method == "GET":
            assert request.url.params["with_vector"] == "true"
            result = {"id": 1, "vector": [1, 0], "payload": {"vector_revision": "a"}}
        else:
            body = json.loads(request.content)
            assert body["filter"]["must_not"] == [{"has_id": [1]}]
            assert body["filter"]["must"] == [{"has_id": [2]}]
            assert body["params"]["exact"] and body["limit"] == 1
            result = {"points": [{"id": 2, "score": score, "payload": {"vector_revision": "b"}}]}
        return httpx.Response(200, json={"status": "ok", "result": result})

    client = QdrantClient("http://qdrant.test", 2, transport=httpx.MockTransport(respond))
    policy = Policy(
        version="fixture", thresholds=Thresholds(title_abstract_both=0.5, mixed=0.5, title_both=0.5)
    )
    profile = {"model": "fake", "space": "fixture", "dimensions": 2}
    hits, anomalies = compare_vectors(
        client,
        policy,
        1,
        {**profile, "composition": left, "revision": "a"},
        {2: {**profile, "composition": right, "revision": "b"}},
    )
    assert not anomalies
    assert bool(hits) == (score >= 0.5)
    if hits:
        assert hits[2]["composition"] == mode


def test_qdrant_diagnostics_for_missing_invalid_and_unexpected_points() -> None:
    def respond(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "result": {
                    "points": [
                        {"id": 1, "score": 1, "payload": {"vector_revision": "own"}},
                        {"id": 99, "score": 1, "payload": {}},
                        {"id": 2, "score": "invalid", "payload": {"vector_revision": "b"}},
                        {"id": 3, "score": 1, "payload": {"vector_revision": "obsolete"}},
                        {"id": 4, "score": 0.9, "payload": {"vector_revision": "d"}},
                    ]
                },
            },
        )

    client = QdrantClient("http://qdrant.test", 2, transport=httpx.MockTransport(respond))
    scores, anomalies = client.article_scores(1, [1, 0], {2: "b", 3: "c", 4: "d", 5: "e"})
    assert scores == {4: 0.9}
    assert anomalies == {
        "qdrant_invalid_response",
        "point_missing",
        "qdrant_unexpected_point",
        "point_revision_mismatch",
    }


def test_migration_backfills_the_same_keys_as_orm(engines, drop_notification_schema):
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.models import Article

    revision = import_module("migrations.versions.0012_article_dedup")
    case_revision = import_module("migrations.versions.0013_case_dedup")
    review_revision = import_module("migrations.versions.0014_duplicate_review")
    with engines[0].connect() as connection, connection.begin() as transaction:
        drop_notification_schema(connection)
        with Operations.context(MigrationContext.configure(connection)):
            review_revision.downgrade()
            case_revision.downgrade()
            revision.downgrade()
            source_id = connection.scalar(
                text("INSERT INTO sources(name) VALUES ('Synthetic source') RETURNING id")
            )
            fields = {
                "source": source_id,
                "title": "IL-6 CAFE\u0301",
                "doi": "https://doi.org/10.4321/Ab%3BC",
                "sha": "AA" * 32,
            }
            article_id = connection.scalar(
                text(
                    "INSERT INTO articles(source_id, title, doi, sha256, discovered_at, status) "
                    "VALUES (:source, :title, :doi, :sha, now(), 'discarded') RETURNING id"
                ),
                fields,
            )
            revision.upgrade()
        with Session(connection) as db:
            historical = db.get_one(Article, article_id)
            fresh = Article(
                source_id=source_id,
                title=fields["title"],
                doi=fields["doi"],
                sha256=fields["sha"],
                discovered_at=historical.discovered_at,
                status="discovered",
            )
            db.add(fresh)
            db.flush()
            assert (historical.title_key, historical.doi_key, historical.sha256_key) == (
                fresh.title_key,
                fresh.doi_key,
                fresh.sha256_key,
            )
            assert historical.title == fields["title"]
        transaction.rollback()


def test_concurrent_indexing_and_pair_enrichment(engines, monkeypatch) -> None:
    import os
    from concurrent.futures import ThreadPoolExecutor
    from datetime import UTC, datetime
    from threading import Barrier
    from uuid import uuid4

    from alembic import command
    from alembic.config import Config
    from fakes import FakeEmbeddings
    from sqlalchemy import create_engine, select, text
    from sqlalchemy.orm import Session, sessionmaker

    from agent.article_dedup import check_article, save_candidate
    from agent.article_similarity import process_comparison
    from agent.indexing import process_next
    from app.indexing_jobs import enqueue_indexing
    from app.models import Article, AuditEvent, DuplicateCandidate, Source

    real_url = os.getenv("TEST_QDRANT_URL")
    if not real_url:
        pytest.skip("Set TEST_QDRANT_URL for the concurrent PostgreSQL and Qdrant scenario")
    # Independent connections need committed fixtures; isolate their immutable audit events.
    name = f"t21_test_{uuid4().hex}"
    owner = engines[0]
    with owner.connect().execution_options(isolation_level="AUTOCOMMIT") as admin:
        admin.execute(text(f"CREATE DATABASE {name}"))
        dedicated = create_engine(owner.url.set(database=name))
        try:
            with monkeypatch.context() as environment:
                environment.setenv("DB_NAME", name)
                environment.setenv("DB_USER", owner.url.username)
                environment.setenv("DB_PASSWORD", owner.url.password)
                command.upgrade(Config("alembic.ini"), "head")
            sessions = sessionmaker(bind=dedicated)
            with sessions() as db:
                db.execute(text("ALTER TABLE articles ALTER COLUMN id RESTART WITH 1000000000"))
                source = Source(name="Synthetic concurrent source")
                db.add(source)
                db.flush()
                articles = [
                    Article(
                        source_id=source.id,
                        title=title,
                        discovered_at=datetime.now(UTC),
                        status="discarded",
                    )
                    for title in ("Synthetic Alpha", "Synthetic Beta", "Synthetic Gamma")
                ]
                db.add_all(articles)
                db.flush()
                left, right, spare = [article.id for article in articles]
                for article_id in (left, right):
                    enqueue_indexing(db, article_id=article_id)
                db.commit()

            policy = Policy(
                version="concurrent-fixture",
                thresholds=Thresholds(title_abstract_both=0, mixed=0, title_both=0),
            )
            for article_id in (left, right):
                with sessions() as db:
                    check_article(db, article_id, None, False)

            barrier = Barrier(2)

            class OverlappingEmbeddings(FakeEmbeddings):
                def embed(self, texts):
                    barrier.wait(timeout=10)
                    return super().embed(texts)

            def index_then_compare() -> None:
                client = QdrantClient(real_url, 8)
                assert process_next(sessions, OverlappingEmbeddings(), client, "race-fixture")
                assert process_comparison(sessions, client, policy)

            with ThreadPoolExecutor(max_workers=2) as pool:
                tasks = [pool.submit(index_then_compare) for _ in range(2)]
                for task in tasks:
                    task.result(timeout=30)
            with sessions() as db:
                pair = db.scalars(select(DuplicateCandidate)).one()
                assert (pair.article_low_id, pair.article_high_id) == (left, right)
                assert len(pair.evidence) == 1

                with db.begin_nested() as rollback:
                    assert save_candidate(db, left, spare, None, {"rolled_back": {}})
                    rollback.rollback()
                assert db.scalars(select(DuplicateCandidate)).one().id == pair.id

            write_barrier = Barrier(2)

            def write_pair(origin: int, other: int, evidence_key: str) -> None:
                with Session(dedicated) as db:
                    write_barrier.wait(timeout=10)
                    assert save_candidate(db, origin, other, None, {evidence_key: {}})
                    db.commit()

            with ThreadPoolExecutor(max_workers=2) as pool:
                tasks = [
                    pool.submit(write_pair, left, spare, "exact_a"),
                    pool.submit(write_pair, spare, left, "exact_b"),
                ]
                for task in tasks:
                    task.result(timeout=30)
            with sessions() as db:
                candidate = db.scalars(
                    select(DuplicateCandidate).where(DuplicateCandidate.article_high_id == spare)
                ).one()
                assert set(candidate.evidence) == {"exact_a", "exact_b"}
                detected = db.scalars(
                    select(AuditEvent).where(AuditEvent.action == "article.duplicate_detected")
                ).all()
                assert len(detected) == 3
            with sessions() as reader:
                stale = reader.scalars(
                    select(DuplicateCandidate).where(DuplicateCandidate.article_high_id == spare)
                ).one()
                with sessions() as writer:
                    assert save_candidate(writer, left, spare, None, {"external": {}})
                    writer.commit()
                assert "external" not in stale.evidence
                assert save_candidate(reader, left, spare, None, {"local": {}})
                reader.commit()
                assert set(stale.evidence) == {"exact_a", "exact_b", "external", "local"}
            metadata_barrier = Barrier(2)

            def update_then_compare(article_id: int) -> None:
                with sessions() as db:
                    db.get_one(Article, article_id).doi = "10.1234/concurrent"
                    db.flush()
                    metadata_barrier.wait(timeout=10)
                    db.commit()
                    check_article(db, article_id, None, False)

            with ThreadPoolExecutor(max_workers=2) as pool:
                tasks = [
                    pool.submit(update_then_compare, article_id) for article_id in (left, right)
                ]
                for task in tasks:
                    task.result(timeout=30)
            with sessions() as db:
                candidate = db.scalars(
                    select(DuplicateCandidate).where(DuplicateCandidate.article_high_id == right)
                ).one()
                assert len(candidate.evidence) == 2
                [exact] = [value for value in candidate.evidence.values() if "criterion" in value]
                assert exact["criterion"] == "doi"
        finally:
            dedicated.dispose()
            admin.execute(text(f"DROP DATABASE {name}"))


def test_separate_spaces_with_identical_dimensions_are_not_comparable():
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/collections/articles":
            return cosine_collection()
        assert request.method == "GET"
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "result": {"id": 1, "vector": [1, 0], "payload": {"vector_revision": "a"}},
            },
        )

    client = QdrantClient("http://qdrant.test", 2, transport=httpx.MockTransport(respond))
    policy = Policy(
        version="fixture", thresholds=Thresholds(title_abstract_both=0, mixed=0, title_both=0)
    )
    profile = {"model": "fake", "space": "one", "dimensions": 2, "composition": "title"}
    hits, anomalies = compare_vectors(
        client,
        policy,
        1,
        {**profile, "revision": "a"},
        {2: {**profile, "space": "other", "revision": "b"}},
    )
    assert hits == {} and anomalies == {"vector_profile_incompatible"}


def test_qdrant_does_not_stop_at_first_batch():
    seen = []

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/collections/articles":
            return cosine_collection()
        if request.method == "GET":
            result = {"id": 1, "vector": [1, 0], "payload": {"vector_revision": "a"}}
        else:
            body = json.loads(request.content)
            ids = body["filter"]["must"][0]["has_id"]
            seen.extend(ids)
            assert body["limit"] == len(ids) <= BATCH_SIZE
            result = {
                "points": [
                    {
                        "id": key,
                        "score": 1 if key == BATCH_SIZE + 2 else 0,
                        "payload": {"vector_revision": str(key)},
                    }
                    for key in ids
                ]
            }
        return httpx.Response(200, json={"status": "ok", "result": result})

    client = QdrantClient("http://qdrant.test", 2, transport=httpx.MockTransport(respond))
    policy = Policy(
        version="fixture", thresholds=Thresholds(title_abstract_both=0.5, mixed=0.5, title_both=0.5)
    )
    profile = {"model": "fake", "space": "one", "dimensions": 2, "composition": "title"}
    targets = {key: {**profile, "revision": str(key)} for key in range(2, BATCH_SIZE + 3)}
    hits, anomalies = compare_vectors(client, policy, 1, {**profile, "revision": "a"}, targets)
    assert seen == list(targets)
    assert not anomalies and list(hits) == [BATCH_SIZE + 2]


def test_qdrant_rejects_non_cosine_collection():
    from app.qdrant_client import QdrantError

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/collections/articles"
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "result": {"config": {"params": {"vectors": {"size": 2, "distance": "Dot"}}}},
            },
        )

    client = QdrantClient("http://qdrant.test", 2, transport=httpx.MockTransport(respond))
    with pytest.raises(QdrantError, match="vector_profile_incompatible"):
        client.article_vector(1, "verified-revision")


def test_readiness_requires_a_known_embedding_space():
    profile = {
        "version": "article-index-v1",
        "space": "fixture",
        "model": "fake",
        "dimensions": 2,
        "preprocessing": "article-document-v1",
        "composition": "title",
        "revision": "a",
        "input_hash": "present",
    }
    assert verified_profile(profile)
    assert not verified_profile({**profile, "space": "unspecified"})
    assert not verified_profile({**profile, "input_hash": None})
