"""Prompt regression on a golden set (plan 11, ADR 0030): manual, never in CI.

    python -m evaluation.prompt_regression screening <golden.json> [--version 3]
    python -m evaluation.prompt_regression extraction <golden.json> [--version 3]
    ... --call-model     # only with the requester's OK: article text goes to Azure

Without --call-model nothing leaves the machine: it prints how many articles and characters a
run would send. With it, every golden article goes through `LLMProvider` with the given prompt
version, and the answers are compared with the annotations. Nothing is written to the database
or the audit trail; the output holds counts only, never the model's reasons or field values.
"""

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from agent import case_extraction, screening
from agent.case_schema import CaseFields, load_fields
from agent.criteria_registry import active_criteria
from agent.prefilter import ProductTerms
from agent.prompt_registry import RenderedPrompt, load_prompt
from agent.providers import LLMError, LLMProvider, Outcome
from app.extraction import ExtractedArticle
from app.models import Article, Product
from app.ocr import Block
from evaluation import metrics
from evaluation.golden import GoldenSet, load


@dataclass
class Item:
    key: str
    input_text: str
    text: ExtractedArticle


def products(db: Session) -> list[ProductTerms]:
    """The monitored products as the search uses them (agent/graph.py)."""
    return [
        ProductTerms(p.id, (p.active_ingredient, *p.brand_names, *p.synonyms))
        for p in db.scalars(select(Product).order_by(Product.id))
    ]


def items(db: Session, storage_path: Path, golden: GoldenSet) -> list[Item]:
    """The input each golden article gives the model, built as the pipeline builds it."""
    result = []
    for article in golden.articles:
        if golden.synthetic:
            text = ExtractedArticle(
                article_id=0,
                engine="synthetic",
                blocks=[Block(index=i, label="text", text=t) for i, t in enumerate(article.text)],
            )
            stored = Article(title=article.title)
        else:
            path = storage_path / "extracted" / f"{article.article_id}.json"
            text = ExtractedArticle.model_validate_json(path.read_bytes())
            stored = db.get_one(Article, article.article_id)
        result.append(Item(article.key, screening.build_input(db, stored, text), text))
    return result


def prompt(stage: str, version: int, db: Session) -> tuple[RenderedPrompt, CaseFields | None]:
    terms = screening.render_products(products(db))
    if stage == "screening":
        rendered = load_prompt("screening", version).render(
            products=terms, criteria=active_criteria(db).render()
        )
        return rendered, None
    fields = load_fields(db)
    return load_prompt("case_extraction", version).render(
        products=terms, fields=fields.render()
    ), fields


def run(
    stage: str,
    golden: GoldenSet,
    work: list[Item],
    rendered: RenderedPrompt,
    fields: CaseFields | None,
    llm: LLMProvider,
) -> dict:
    """Call the model on every item; a failed call is not judged (ADR 0012)."""
    predicted: dict[str, metrics.Prediction] = {}
    outcomes: dict[str, int] = {}
    tokens = {"input": 0, "output": 0, "calls_without_tokens": 0}
    relevant = {a.key for a in golden.articles if a.relevant}
    for item in work:
        if stage == "extraction" and item.key not in relevant:
            continue  # extraction only follows a positive screening
        if len(item.input_text) > screening.MAX_INPUT_CHARACTERS:
            outcome = Outcome.TOO_LONG.value
            predicted[item.key] = metrics.Prediction(metrics.NOT_JUDGED)
        else:
            try:
                if stage == "screening":
                    result = llm.generate(rendered, item.input_text, screening.ScreeningOutput)
                    predicted[item.key] = metrics.Prediction(result.output.decision)
                else:
                    result = llm.generate(
                        rendered, item.input_text, case_extraction.ExtractionOutput
                    )
                    problem = case_extraction.find_problem(result.output, fields, item.text)
                    if problem:
                        raise LLMError(Outcome.INVALID_OUTPUT, problem, result)
                    predicted[item.key] = metrics.Prediction(
                        metrics.POSITIVE,
                        [{f.key: f.value for f in case.fields} for case in result.output.cases],
                    )
                outcome = Outcome.SUCCEEDED.value
                info = result
            except LLMError as error:
                outcome, info = error.outcome.value, error.info
                predicted[item.key] = metrics.Prediction(metrics.NOT_JUDGED)
            if info.input_tokens is None:
                tokens["calls_without_tokens"] += 1
            tokens["input"] += info.input_tokens or 0
            tokens["output"] += info.output_tokens or 0
        outcomes[outcome] = outcomes.get(outcome, 0) + 1
    report = {"prompt": rendered.version, "outcomes": outcomes, "tokens": tokens}
    if stage == "screening":
        report["screening"] = metrics.screening(golden, predicted)
    else:
        subset = golden.model_copy(
            update={"articles": [a for a in golden.articles if a.key in relevant]}
        )
        report["extraction"] = metrics.fields(subset, predicted)
    return report


def dry_run(work: list[Item]) -> dict:
    sizes = [len(item.input_text) for item in work]
    return {
        "articles": len(work),
        "characters": sum(sizes),
        "over_the_limit": sum(size > screening.MAX_INPUT_CHARACTERS for size in sizes),
        "note": "nothing was sent; add --call-model to call the model",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evaluation.prompt_regression")
    parser.add_argument("stage", choices=("screening", "extraction"))
    parser.add_argument("golden", type=Path)
    parser.add_argument("--version", type=int, help="prompt version; default: the one in use")
    parser.add_argument("--call-model", action="store_true")
    args = parser.parse_args(argv)
    version = (
        args.version
        or (screening.PROMPT if args.stage == "screening" else case_extraction.PROMPT)[1]
    )

    from agent.azure import azure_llm
    from app.config import Settings
    from app.db import session_factory

    settings = Settings()
    golden = load(args.golden)
    with session_factory()() as db:
        try:
            work = items(db, settings.storage_path, golden)
            rendered, fields = prompt(args.stage, version, db)
        finally:
            db.rollback()  # read only
    if not args.call_model:
        result = dry_run(work)
    else:
        result = run(args.stage, golden, work, rendered, fields, azure_llm(settings))
        if golden.synthetic:
            result["label"] = "synthetic baseline"
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
