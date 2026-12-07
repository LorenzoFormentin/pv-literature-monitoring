"""Serialize article graph entry points using the lifetime of the checkpoint connection."""

from contextlib import contextmanager
from datetime import datetime

from langgraph.checkpoint.postgres import PostgresSaver
from sqlalchemy import text

ORPHAN = text("""
    SELECT execution.article_id, execution.search_run_id,
           execution.backend_pid, execution.backend_start
    FROM article_graph_executions execution
    WHERE NOT EXISTS (
        SELECT 1 FROM pg_stat_activity active
        WHERE active.pid = execution.backend_pid AND active.backend_start = execution.backend_start
    ) AND NOT EXISTS (
        SELECT 1 FROM duplicate_pauses pause
        WHERE pause.article_id = execution.article_id AND pause.completed_at IS NULL
    )
    ORDER BY execution.article_id
    LIMIT 1
""")

# The short advisory transaction lock serializes registration and ends before invocation.
# Registration uses the negative article ID. The row still identifies the exact article.
CLAIM = """
INSERT INTO article_graph_executions (article_id, search_run_id, backend_pid, backend_start)
SELECT %s, %s, pid, backend_start FROM pg_stat_activity WHERE pid = pg_backend_pid()
ON CONFLICT (article_id) DO UPDATE SET
    search_run_id = EXCLUDED.search_run_id, backend_pid = EXCLUDED.backend_pid,
    backend_start = EXCLUDED.backend_start
WHERE NOT EXISTS (
    SELECT 1 FROM pg_stat_activity active
    WHERE active.pid = article_graph_executions.backend_pid
      AND active.backend_start = article_graph_executions.backend_start
)
RETURNING article_id
"""


@contextmanager
def graph_execution(  # noqa: ANN201
    saver: PostgresSaver,
    article_id: int,
    run_id: int,
    *,
    orphan: tuple[int, datetime] | None = None,
):
    """A competing process cannot enter while the registered checkpoint session is alive."""
    connection = saver.conn
    with connection.transaction():
        connection.execute("SELECT pg_advisory_xact_lock(%s)", (-article_id,))
        # A newer execution could have claimed the article since the orphan scan.
        eligible = (
            orphan is None
            or connection.execute(
                "SELECT 1 FROM article_graph_executions WHERE article_id = %s "
                "AND search_run_id = %s AND backend_pid = %s AND backend_start = %s",
                (article_id, run_id, *orphan),
            ).fetchone()
            is not None
        )
        claimed = (
            eligible and connection.execute(CLAIM, (article_id, run_id)).fetchone() is not None
        )
    yield claimed
    if claimed:
        connection.execute(
            "DELETE FROM article_graph_executions WHERE article_id = %s "
            "AND backend_pid = pg_backend_pid()",
            (article_id,),
        )
