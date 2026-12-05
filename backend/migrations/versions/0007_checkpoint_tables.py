"""Tables of the LangGraph PostgreSQL checkpointer (T14, ADR 0013).

The application role cannot create tables, so PostgresSaver.setup() is never called: this copies
the statements of langgraph-checkpoint-postgres 3.2.1, indexes without CONCURRENTLY (the tables
are new), and records its versions 0-9. A library release that adds migrations needs a new
revision here (tests/test_checkpointer.py fails until then).
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints", "checkpoint_migrations")
LIBRARY_MIGRATIONS = 10


def upgrade() -> None:
    op.execute("CREATE TABLE checkpoint_migrations (v INTEGER PRIMARY KEY)")
    op.execute("""
        CREATE TABLE checkpoints (
            thread_id TEXT NOT NULL,
            checkpoint_ns TEXT NOT NULL DEFAULT '',
            checkpoint_id TEXT NOT NULL,
            parent_checkpoint_id TEXT,
            type TEXT,
            checkpoint JSONB NOT NULL,
            metadata JSONB NOT NULL DEFAULT '{}',
            PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
        )
    """)
    op.execute("""
        CREATE TABLE checkpoint_blobs (
            thread_id TEXT NOT NULL,
            checkpoint_ns TEXT NOT NULL DEFAULT '',
            channel TEXT NOT NULL,
            version TEXT NOT NULL,
            type TEXT NOT NULL,
            blob BYTEA,
            PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
        )
    """)
    op.execute("""
        CREATE TABLE checkpoint_writes (
            thread_id TEXT NOT NULL,
            checkpoint_ns TEXT NOT NULL DEFAULT '',
            checkpoint_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            idx INTEGER NOT NULL,
            channel TEXT NOT NULL,
            type TEXT,
            blob BYTEA NOT NULL,
            task_path TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
        )
    """)
    for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
        op.execute(f"CREATE INDEX {table}_thread_id_idx ON {table} (thread_id)")
    op.execute(
        f"INSERT INTO checkpoint_migrations (v) SELECT generate_series(0, {LIBRARY_MIGRATIONS - 1})"
    )
    # The application only reads the version table; the others keep the default DML rights.
    op.execute("""
        DO $$
        DECLARE grantee_name text;
        BEGIN
            FOR grantee_name IN
                SELECT DISTINCT grantee FROM information_schema.role_table_grants
                WHERE table_schema = 'public' AND table_name = 'checkpoint_migrations'
                  AND grantee <> current_user
            LOOP
                EXECUTE format('REVOKE ALL ON checkpoint_migrations FROM %I', grantee_name);
                EXECUTE format('GRANT SELECT ON checkpoint_migrations TO %I', grantee_name);
            END LOOP;
        END $$;
    """)


def downgrade() -> None:
    for table in TABLES:
        op.drop_table(table)
