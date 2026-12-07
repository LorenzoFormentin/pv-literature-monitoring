"""Requeue one saved record for the indexing worker."""

import argparse

from agent.article_dedup import requeue_comparison
from agent.indexing import requeue_record
from app.config import Settings
from app.db import get_session


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("collection", choices=("articles", "cases"))
    parser.add_argument("id", type=int)
    parser.add_argument("--comparison-only", action="store_true")
    args = parser.parse_args()
    if args.comparison_only and args.collection != "articles":
        parser.error("--comparison-only requires the articles collection")
    settings = Settings()
    with get_session() as db:
        try:
            if not args.comparison_only:
                requeue_record(db, args.collection, args.id, settings.storage_path)
            if args.collection == "articles":
                requeue_comparison(db, args.id)
        except ValueError as error:
            parser.error(str(error))
        db.commit()
    print(f"Queued {args.collection}/{args.id}. INDEXING_ENABLED controls processing.")


if __name__ == "__main__":
    main()
