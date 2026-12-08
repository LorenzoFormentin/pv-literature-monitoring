"""Run with all domain writers stopped to establish the silent T25 baseline."""

from app.db import get_session
from app.notification_work import baseline_batch


def main() -> None:
    while True:
        with get_session() as db:
            done = baseline_batch(db)
            db.commit()
        if done:
            print("Notification baseline complete. T25 producers are enabled.")
            return


if __name__ == "__main__":
    main()
