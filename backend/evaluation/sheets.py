"""Golden set work on the local machine (ADR 0030). Reads the database, never writes it.

    python -m evaluation.sheets select --runs 3 4 [--discarded 20] [--seed 28]
    python -m evaluation.sheets import <folder under STORAGE_PATH/golden>
    python -m evaluation.sheets check <golden.json>
    python -m evaluation.sheets measure <golden.json>
    python -m evaluation.sheets report --runs 3 4

`select` writes the annotation sheets for the operators under STORAGE_PATH/golden/, `import`
turns the annotated sheets into golden.json next to them. The output of `check`, `measure` and
`report` holds counts and keys only, never article text or field values.
"""

import argparse
import json
import random
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from agent.case_schema import load_fields
from app.models import Article, Source
from evaluation import golden as g
from evaluation import metrics

# Articles that passed the keyword pre-filter: all of them are candidates.
REACHED_SCREENING = (
    "selected",
    "screened_in",
    "screened_out",
    "screening_failed",
    "cases_created",
    "no_case_found",
    "extraction_failed",
)
DISCARDED_SAMPLE = 20  # negatives too, or the sensitivity of the pre-filter is never measured
SEED = 28


def candidates(
    db: Session, storage_path: Path, run_ids: list[int], discarded: int, seed: int
) -> tuple[list[g.SheetArticle], dict]:
    """Every article of the runs that reached the screening, plus a fixed-seed sample of the
    articles the pre-filter discarded. Only articles with a stored original and extracted text."""
    rows = db.execute(
        select(Article, Source.name)
        .join(Source, Source.id == Article.source_id)
        .where(Article.search_run_id.in_(run_ids))
        .order_by(Article.id)
    ).all()
    usable, skipped = [], 0
    for article, source in rows:
        text = storage_path / "extracted" / f"{article.id}.json"
        if article.sha256 and text.is_file():
            usable.append((article, source, text))
        elif article.status in REACHED_SCREENING or article.status == "discarded":
            skipped += 1
    reached = [row for row in usable if row[0].status in REACHED_SCREENING]
    pool = [row for row in usable if row[0].status == "discarded"]
    sample = random.Random(seed).sample(pool, min(discarded, len(pool)))
    # Ordered by id with neutral keys: the sheet does not say which were discarded (blind).
    chosen = sorted(reached + sample, key=lambda row: row[0].id)
    articles = [
        g.SheetArticle(
            key=f"A{number:03d}",
            article_id=article.id,
            source=source,
            title=article.title,
            url=article.url,
            original_sha256=article.sha256.lower(),
            text_sha256=g.sha256_file(text),
        )
        for number, (article, source, text) in enumerate(chosen, 1)
    ]
    selection = {
        "runs": run_ids,
        "reached_screening": len(reached),
        "discarded_sample": len(sample),
        "discarded_total": len(pool),
        "skipped_without_text": skipped,
        "seed": seed,
    }
    return articles, selection


def select_command(db: Session, storage_path: Path, args: argparse.Namespace) -> dict:
    articles, selection = candidates(db, storage_path, args.runs, args.discarded, args.seed)
    if not articles:
        raise ValueError("No candidate article in these runs")
    fields = load_fields(db)
    today = datetime.now(UTC).date()
    folder = g.inside_golden_folder(
        storage_path,
        g.golden_folder(storage_path) / f"{today}-runs-{'-'.join(map(str, args.runs))}",
    )
    g.write_sheets(
        folder,
        g.Manifest(
            format=g.SHEET_FORMAT,
            created_on=today,
            case_schema_version=fields.version,
            field_keys=fields.keys,
            selection=selection,
            articles=articles,
        ),
    )
    return {"folder": str(folder), "articles": len(articles), **selection}


def stale(db: Session, storage_path: Path, golden: g.GoldenSet) -> list[str]:
    ids = [a.article_id for a in golden.articles if a.article_id is not None]
    recorded = {
        article_id: (sha or "").lower() or None
        for article_id, sha in db.execute(
            select(Article.id, Article.sha256).where(Article.id.in_(ids))
        )
    }
    return g.stale_articles(golden, storage_path, recorded)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evaluation.sheets")
    commands = parser.add_subparsers(dest="command", required=True)
    chosen = commands.add_parser("select")
    chosen.add_argument("--runs", type=int, nargs="+", required=True)
    chosen.add_argument("--discarded", type=int, default=DISCARDED_SAMPLE)
    chosen.add_argument("--seed", type=int, default=SEED)
    commands.add_parser("import").add_argument("folder", type=Path)
    commands.add_parser("check").add_argument("golden", type=Path)
    commands.add_parser("measure").add_argument("golden", type=Path)
    commands.add_parser("report").add_argument("--runs", type=int, nargs="+", required=True)
    args = parser.parse_args(argv)

    from app.config import Settings
    from app.db import session_factory

    storage_path = Settings().storage_path
    try:
        if args.command == "import":
            folder = g.inside_golden_folder(storage_path, args.folder)
            golden = g.read_sheets(folder)
            result = {
                "golden": str(g.write_golden(folder, golden)),
                "articles": len(golden.articles),
            }
            print(json.dumps(result, indent=2))
            return 0
        golden = g.load(args.golden) if args.command in ("check", "measure") else None
        with session_factory()() as db:
            try:
                if args.command == "select":
                    result = select_command(db, storage_path, args)
                elif args.command == "report":
                    result = metrics.operational(db, args.runs)
                else:
                    problems = [] if golden.synthetic else stale(db, storage_path, golden)
                    result = {"articles": len(golden.articles), "stale": problems}
                    if args.command == "measure":
                        if problems:
                            raise ValueError("Stale items: annotate them again or remove them")
                        result = metrics.evaluate(
                            db, golden, metrics.article_map(golden), "golden set (real)"
                        )
            finally:
                db.rollback()  # read only
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
