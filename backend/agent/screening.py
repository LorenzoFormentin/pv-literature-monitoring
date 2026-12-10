"""llm_screening (plan 6, node 6): does the article describe a possible adverse event for a
monitored product, and does an exclusion criterion apply? The first node calling a model (ADR 0014).

A call that did not judge is never "excluded" and never "no case": the article stays not judged.
"""

import hashlib
from typing import Annotated, Literal, Self

from pydantic import StringConstraints, model_validator
from sqlalchemy.orm import Session

from agent.criteria_registry import Criteria, active_criteria
from agent.deps import Deps
from agent.prefilter import ProductTerms, products_hash
from agent.prompt_registry import RenderedPrompt, load_prompt
from agent.providers import LLMError, LLMOutput, LLMResult, Outcome
from app.audit import AgentDetails, Event, record_event
from app.config import Settings
from app.extraction import ExtractedArticle
from app.models import Article, Journal, ScreeningResult

PROMPT = ("screening", 2)
# TODO(info-mancante): context length of the Azure deployment. Provisional guess (ADR 0014): the
# text is not sent, and not cut either, above it. Change it after `python -m agent.check_azure`.
MAX_INPUT_CHARACTERS = Settings().llm_max_input_characters  # LLM_MAX_INPUT_CHARACTERS
FINAL = ("screened_in", "screened_out")


class Passage(LLMOutput):
    block_index: int


class ScreeningOutput(LLMOutput):
    max_output_tokens = 3_000  # room for the reasoning of the model besides the short answer
    decision: Literal["relevant", "not_relevant", "excluded", "safety_information"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    excluded_by: list[str]
    passages: list[Passage]

    @model_validator(mode="after")
    def criteria_only_when_excluded(self) -> Self:
        if (self.decision == "excluded") != bool(self.excluded_by):
            raise ValueError("excluded_by is required for an exclusion, and only then")
        return self


def render_products(products: list[ProductTerms]) -> str:
    return "\n".join(
        f"- {terms[0]}" + (f" (other names: {', '.join(terms[1:])})" if terms[1:] else "")
        for _, terms in products
    )


def build_input(db: Session, article: Article, text: ExtractedArticle) -> str:
    journal = db.get(Journal, article.journal_id) if article.journal_id else None
    head = [f"Title: {article.title}"]
    if journal:
        head.append(f"Journal: {journal.name}")
    if article.publication_year:
        head.append(f"Year: {article.publication_year}")
    return "\n".join(head) + "\n\n" + "\n\n".join(f"[{b.index}] {b.text}" for b in text.blocks)


def prompt_for(criteria: Criteria, products: list[ProductTerms]) -> RenderedPrompt:
    return load_prompt(*PROMPT).render(
        products=render_products(products), criteria=criteria.render()
    )


def check_ready(db: Session) -> None:
    """Raises if the active criteria or the prompt cannot be loaded: checked before a search."""
    prompt_for(active_criteria(db), [ProductTerms(0, ("x",))])


def screen_article(
    deps: Deps,
    article_id: int,
    run_id: int,
    products: list[ProductTerms],
    text: ExtractedArticle,
) -> bool:
    """Judge one article and record it. True if it was judged."""
    with deps.session() as db:
        criteria = active_criteria(db)
        prompt = prompt_for(criteria, products)
        input_text = build_input(db, db.get_one(Article, article_id), text)
    new_value = {"criteria_version": criteria.version, "products_hash": products_hash(products)}

    def fail(details: AgentDetails, reason: str) -> bool:
        _record_failure(deps, article_id, run_id, details, reason, new_value)
        return False

    if len(input_text) > MAX_INPUT_CHARACTERS:
        return fail(
            AgentDetails(
                prompt_version=prompt.version,
                input_hash=hashlib.sha256(input_text.encode()).hexdigest(),
                outcome=Outcome.TOO_LONG,
            ),
            f"{Outcome.TOO_LONG}: {len(input_text)} characters, limit {MAX_INPUT_CHARACTERS}",
        )
    try:
        result = deps.llm.generate(prompt, input_text, ScreeningOutput)
    except LLMError as error:
        return fail(error.agent_details, str(error))
    if unknown := set(result.output.excluded_by) - criteria.ids:
        # Fits the schema but names a criterion that does not exist: not usable.
        return fail(
            result.agent_details(Outcome.INVALID_OUTPUT),
            f"{Outcome.INVALID_OUTPUT}: unknown criteria {sorted(unknown)}",
        )
    _record_judgement(deps, article_id, run_id, result, criteria, prompt, text, new_value)
    return True


def _record_failure(
    deps: Deps,
    article_id: int,
    run_id: int,
    details: AgentDetails,
    reason: str,
    new_value: dict[str, str],
) -> None:
    with deps.session() as db:
        db.get_one(Article, article_id).status = "screening_failed"
        record_event(
            db,
            Event(
                actor_type="agent",
                action="article.screening_failed",
                article_id=article_id,
                search_run_id=run_id,
                new_value=new_value,
                reason=reason,
                agent_details=details,
            ),
        )
        db.commit()


def _record_judgement(
    deps: Deps,
    article_id: int,
    run_id: int,
    result: LLMResult[ScreeningOutput],
    criteria: Criteria,
    prompt: RenderedPrompt,
    text: ExtractedArticle,
    new_value: dict[str, str],
) -> None:
    output = result.output
    blocks = {block.index: block for block in text.blocks}
    # Page and position come from the extraction, never from the model.
    passages = [
        {
            "block_index": p.block_index,
            "locations": [loc.model_dump() for loc in blocks[p.block_index].locations],
        }
        for p in output.passages
        if p.block_index in blocks
    ]
    with deps.session() as db:
        row = ScreeningResult(
            article_id=article_id,
            search_run_id=run_id,
            decision=output.decision,
            reason=output.reason,
            excluded_by=output.excluded_by,
            passages=passages,
            criteria_version=criteria.version,
            prompt_version=prompt.version,
            model=result.model or "",
        )
        db.add(row)
        db.flush()
        db.get_one(Article, article_id).status = (
            "screened_in" if output.decision == "relevant" else "screened_out"
        )
        record_event(
            db,
            Event(
                actor_type="agent",
                action="article.screened",
                article_id=article_id,
                search_run_id=run_id,
                new_value=new_value
                | {
                    "decision": output.decision,
                    "excluded_by": output.excluded_by,
                    "screening_result_id": row.id,
                },
                reason=output.reason,
                agent_details=result.agent_details(Outcome.SUCCEEDED),
            ),
        )
        db.commit()
