"""Requeue one failed duplicate pause after its checkpoint has been inspected."""

import argparse

from sqlalchemy import func, select

from agent.duplicate_pause import audit, checkpoint_action
from agent.graph import build_graph, checkpointer, graph_execution
from app.models import DuplicatePause
from app.worker import _deps


def require_failed(pause: DuplicatePause | None) -> None:
    if pause is None or pause.state != "failed" or pause.completed_at or pause.lease:
        raise ValueError("Expected a failed, incomplete pause without a live lease")


def requeue_failed_pause(deps, pause_id: int) -> None:  # noqa: ANN001
    with deps.session() as db:
        pause = db.get(DuplicatePause, pause_id)
        require_failed(pause)
        article_id, run_id = pause.article_id, pause.search_run_id
    with checkpointer() as saver, graph_execution(saver, article_id, run_id) as acquired:
        if not acquired:
            raise ValueError("The article has a live checkpointer session")
        graph = build_graph(deps).compile(checkpointer=saver)
        snapshot = graph.get_state({"configurable": {"thread_id": str(article_id)}})
        with deps.session() as db:
            pause = db.scalar(
                select(DuplicatePause).where(DuplicatePause.id == pause_id).with_for_update()
            )
            require_failed(pause)
            action = checkpoint_action(pause, snapshot)
            if action == "incompatible":
                raise ValueError("Incompatible checkpoint; the failed pause has been preserved")
            audit(
                db,
                pause,
                "requeued",
                previous_diagnostic=pause.diagnostic,
                checkpoint_action=action,
            )
            pause.state = "recovering"
            pause.attempts = 0
            pause.available_at = db.scalar(select(func.clock_timestamp()))
            db.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pause_id", type=int, help="ID of the failed duplicate pause")
    args = parser.parse_args()
    try:
        requeue_failed_pause(_deps(), args.pause_id)
    except ValueError as error:
        parser.error(str(error))
    print(f"Queued pause {args.pause_id} for checkpoint reconciliation")


if __name__ == "__main__":
    main()
