"""The migrations behind the checkpointer and the article URL (0007, 0008)."""

import importlib

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from langgraph.checkpoint.postgres import PostgresSaver
from sqlalchemy import Engine, text

migration_0007 = importlib.import_module("migrations.versions.0007_checkpoint_tables")
migration_0008 = importlib.import_module("migrations.versions.0008_unique_article_url")


def test_the_library_has_no_migration_we_did_not_copy() -> None:
    assert len(PostgresSaver.MIGRATIONS) == migration_0007.LIBRARY_MIGRATIONS


def test_application_role_uses_the_checkpoint_tables(engines: tuple[Engine, Engine]) -> None:
    with engines[1].connect() as connection:
        rows = connection.execute(
            text("""
                SELECT t, has_table_privilege(t, 'INSERT'), has_table_privilege(t, 'DELETE')
                FROM unnest(ARRAY['checkpoints', 'checkpoint_blobs', 'checkpoint_writes',
                                  'checkpoint_migrations']) AS t
            """)
        ).all()
    assert [tuple(row[1:]) for row in rows] == [(True, True)] * 3 + [(False, False)]


def test_duplicate_urls_stop_the_migration_without_deleting(
    engines: tuple[Engine, Engine],
) -> None:
    with engines[0].connect() as connection:
        transaction = connection.begin()
        connection.execute(text("DROP INDEX uq_articles_source_url"))
        source = connection.scalar(
            text("INSERT INTO sources (name) VALUES ('Duplicate check') RETURNING id")
        )
        insert = text(
            "INSERT INTO articles (source_id, title, url, discovered_at, status) "
            "VALUES (:source, 't', 'https://journal.example.test/1', now(), 'discovered')"
        )
        for _ in range(2):
            connection.execute(insert, {"source": source})
        with Operations.context(MigrationContext.configure(connection)):
            with pytest.raises(RuntimeError, match="Nothing was changed or deleted"):
                migration_0008.upgrade()
        count = text("SELECT count(*) FROM articles WHERE source_id = :source")
        assert connection.scalar(count, {"source": source}) == 2
        transaction.rollback()
