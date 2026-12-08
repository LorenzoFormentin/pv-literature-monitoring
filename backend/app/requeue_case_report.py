"""Queue a new artifact version for a single failed or damaged case report."""

import argparse

from app.case_reports import requeue_report
from app.config import Settings
from app.db import get_session


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report_id", type=int)
    args = parser.parse_args()
    with get_session() as db:
        try:
            report_id = requeue_report(db, args.report_id, Settings().storage_path)
        except ValueError as error:
            parser.error(str(error))
        db.commit()
    print(f"Queued report {report_id}")


if __name__ == "__main__":
    main()
