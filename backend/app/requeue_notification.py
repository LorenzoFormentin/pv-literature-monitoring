"""Requeue one exhausted notification work record without resetting its progress."""

import argparse

from sqlalchemy import func, update

from app.db import get_session
from app.models import NotificationWork


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work_id", type=int)
    args = parser.parse_args()
    with get_session() as db:
        recovered = db.scalar(
            update(NotificationWork)
            .where(
                NotificationWork.id == args.work_id,
                NotificationWork.exhausted_at.is_not(None),
                NotificationWork.completed_at.is_(None),
            )
            .values(attempts=0, exhausted_at=None, available_at=func.clock_timestamp())
            .returning(NotificationWork.id)
        )
        if recovered is None:
            parser.exit(1, "No exhausted notification work with that ID.\n")
        db.commit()
    print(f"Notification work {recovered} queued.")


if __name__ == "__main__":
    main()
