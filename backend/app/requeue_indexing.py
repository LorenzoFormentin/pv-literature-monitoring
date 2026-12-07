"""Requeue one saved record for the indexing worker."""

import argparse

from agent.indexing import requeue_record
from app.config import Settings
from app.db import get_session


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("collection", choices=("articles", "cases"))
    parser.add_argument("id", type=int)
    args = parser.parse_args()
    settings = Settings()
    with get_session() as db:
        try:
            requeue_record(db, args.collection, args.id, settings.storage_path)
        except ValueError as error:
            parser.error(str(error))
        db.commit()
    print(f"Queued {args.collection}/{args.id}. INDEXING_ENABLED controls processing.")


if __name__ == "__main__":
    main()
