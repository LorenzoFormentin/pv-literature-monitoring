"""Requeue one saved record for the indexing worker."""

import argparse

from agent.article_dedup import requeue_comparison
from agent.case_dedup import requeue_comparison as requeue_case_comparison
from agent.case_duplicate_explanation import requeue_explanation
from agent.indexing import requeue_record
from app.config import Settings
from app.db import get_session


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("collection", choices=("articles", "cases", "case-explanations"))
    parser.add_argument("id", type=int)
    parser.add_argument("--comparison-only", action="store_true")
    parser.add_argument("--prompt-version", type=int)
    args = parser.parse_args()
    if args.comparison_only and args.collection == "case-explanations":
        parser.error("--comparison-only requires articles or cases")
    if args.prompt_version is not None and args.collection != "case-explanations":
        parser.error("--prompt-version requires case-explanations")
    settings = Settings()
    with get_session() as db:
        try:
            if args.collection == "case-explanations":
                requeue_explanation(db, args.id, args.prompt_version)
            else:
                if not args.comparison_only:
                    requeue_record(db, args.collection, args.id, settings.storage_path)
                if args.collection == "articles":
                    requeue_comparison(db, args.id)
                else:
                    requeue_case_comparison(db, args.id)
        except ValueError as error:
            parser.error(str(error))
        db.commit()
    print(f"Queued {args.collection}/{args.id}. The worker processes enabled jobs.")


if __name__ == "__main__":
    main()
