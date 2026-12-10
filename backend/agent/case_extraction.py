"""case_extraction (plan 6, node 7): the possible adverse cases of a screened article, with the
value of each field and its passage, and the seriousness the model decides from the event. The
priority is not decided here: it is computed when a case is read (ADR 0027).

One call per article, which can give no case, one case or many. A field the article does not report
stays empty. A call that did not succeed is not an extraction: the article is not discarded and the
next search takes it again (ADR 0015).
"""

import hashlib
from datetime import UTC
from typing import Annotated, Any

from pydantic import StringConstraints
from sqlalchemy.orm import Session

from agent import screening
from agent.case_schema import CRITERION_KEY, SERIOUSNESS_KEY, CaseFields, load_fields
from agent.deps import Deps
from agent.prefilter import ProductTerms, products_hash
from agent.priority_registry import PriorityRules, active_rules
from agent.prompt_registry import RenderedPrompt, load_prompt
from agent.providers import LLMError, LLMOutput, LLMResult, Outcome
from app.audit import AgentDetails, Event, record_event
from app.extraction import ExtractedArticle
from app.indexing_jobs import enqueue_case_comparison, enqueue_indexing
from app.models import Article, Case, CaseField
from app.notification_work import enqueue as enqueue_notification

PROMPT = ("case_extraction", 2)
FINAL = ("cases_created", "no_case_found")


class FieldValue(LLMOutput):
    key: str
    value: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] | None
    passages: list[int]  # numbers of the blocks of the text


class ExtractedCase(LLMOutput):
    fields: list[FieldValue]


class ExtractionOutput(LLMOutput):
    max_output_tokens = 12_000
    cases: list[ExtractedCase]


def prompt_for(fields: CaseFields, products: list[ProductTerms]) -> RenderedPrompt:
    return load_prompt(*PROMPT).render(
        products=screening.render_products(products), fields=fields.render()
    )


def check_ready(db: Session) -> None:
    """Raises if the schema, the rules or the prompt cannot be used: checked before a search."""
    active_rules(db)
    prompt_for(load_fields(db), [ProductTerms(0, ("x",))])


def find_problem(
    output: ExtractionOutput, fields: CaseFields, text: ExtractedArticle
) -> str | None:
    """What makes an answer that fits the JSON schema unusable. Never quotes a value."""
    blocks = {block.index for block in text.blocks}
    definitions = {field.key: field.definition for field in fields.fields}
    for number, case in enumerate(output.cases, 1):
        if sorted(f.key for f in case.fields) != sorted(definitions):
            return f"case {number}: the keys of the fields are not those of the schema"
        values = {f.key: f for f in case.fields}
        for field in case.fields:
            definition = definitions[field.key]
            if field.value is None:
                if field.key == SERIOUSNESS_KEY:
                    return f"case {number}: the seriousness is always decided, never empty"
                continue
            if definition.values and field.value not in definition.values:
                return f"case {number}: {field.key} is not one of the allowed values"
            if definition.derived_from:  # a proposal: it needs the field it derives from
                if values[definition.derived_from].value is None:
                    return (
                        f"case {number}: {field.key} is proposed without {definition.derived_from}"
                    )
                continue
            if not any(index in blocks for index in field.passages):
                return f"case {number}: {field.key} has a value without a passage"
    return None


def extract_cases(
    deps: Deps, article_id: int, run_id: int, products: list[ProductTerms], text: ExtractedArticle
) -> bool:
    """Extract and record. True if the call succeeded (even with no case)."""
    with deps.session() as db:
        fields = load_fields(db)
        rules = active_rules(db)
        prompt = prompt_for(fields, products)
        input_text = screening.build_input(db, db.get_one(Article, article_id), text)
    new_value = {"schema_version": fields.version, "rules_version": rules.version}

    def fail(details: AgentDetails, reason: str) -> bool:
        _record_failure(deps, article_id, run_id, details, reason, new_value)
        return False

    limit = screening.MAX_INPUT_CHARACTERS
    if len(input_text) > limit:
        return fail(
            AgentDetails(
                prompt_version=prompt.version,
                input_hash=hashlib.sha256(input_text.encode()).hexdigest(),
                outcome=Outcome.TOO_LONG,
            ),
            f"{Outcome.TOO_LONG}: {len(input_text)} characters, limit {limit}",
        )
    try:
        result = deps.llm.generate(prompt, input_text, ExtractionOutput)
    except LLMError as error:
        return fail(error.agent_details, str(error))
    if problem := find_problem(result.output, fields, text):
        return fail(
            result.agent_details(Outcome.INVALID_OUTPUT), f"{Outcome.INVALID_OUTPUT}: {problem}"
        )
    _record_cases(deps, article_id, run_id, result, fields, rules, prompt, text, products)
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
        db.get_one(Article, article_id).status = "extraction_failed"
        record_event(
            db,
            Event(
                actor_type="agent",
                action="article.extraction_failed",
                article_id=article_id,
                search_run_id=run_id,
                new_value=new_value,
                reason=reason,
                agent_details=details,
            ),
        )
        db.commit()


def _passages(indexes: list[int], text: ExtractedArticle) -> list[dict[str, Any]]:
    """Page and position come from the extraction, never from the model. The text of the block is
    kept too, so a case stays readable if the text of the article is extracted again (ADR 0015)."""
    blocks = {block.index: block for block in text.blocks}
    found = dict.fromkeys(index for index in indexes if index in blocks)
    return [
        {
            "block_index": index,
            "text": blocks[index].text,
            "locations": [location.model_dump() for location in blocks[index].locations],
        }
        for index in found
    ]


def _record_cases(
    deps: Deps,
    article_id: int,
    run_id: int,
    result: LLMResult[ExtractionOutput],
    fields: CaseFields,
    rules: PriorityRules,
    prompt: RenderedPrompt,
    text: ExtractedArticle,
    products: list[ProductTerms],
) -> None:
    """Cases, their fields and the state of the article, in one transaction: a new attempt can
    never duplicate a case. The audit events hold versions and counts, never the values."""
    details = result.agent_details(Outcome.SUCCEEDED)
    with deps.session() as db:
        article = db.get_one(Article, article_id)
        # The date of discovery in UTC (ADR 0015).
        day_zero = article.discovered_at.astimezone(UTC).date()
        for extracted in result.output.cases:
            values = {field.key: field for field in extracted.fields}
            seriousness = values[SERIOUSNESS_KEY].value if SERIOUSNESS_KEY in values else None
            criterion = values[CRITERION_KEY].value if CRITERION_KEY in values else None
            case = Case(
                article_id=article_id,
                type="possible_adverse_case",
                status="to_be_reviewed",
                seriousness=seriousness,
                seriousness_criterion=criterion,
                day_zero=day_zero,
            )
            db.add(case)
            db.flush()
            enqueue_indexing(db, case_id=case.id, search_run_id=run_id)
            enqueue_case_comparison(db, case.id, run_id)
            enqueue_notification(db, "reconcile_case", case.id)
            filled = proposed = 0
            for field in fields.fields:
                extracted_value = values[field.key]
                passage = None
                if extracted_value.value is not None:
                    filled += 1
                    source = field.definition.derived_from
                    proposed += bool(source)
                    passage = _passages(
                        values[source].passages if source else extracted_value.passages, text
                    )
                db.add(
                    CaseField(
                        case_id=case.id,
                        field_id=field.id,
                        ai_value=extracted_value.value,
                        passage=passage,
                        model=result.model,
                        prompt_version=prompt.version,
                    )
                )
            record_event(
                db,
                Event(
                    actor_type="agent",
                    action="case.created",
                    case_id=case.id,
                    article_id=article_id,
                    search_run_id=run_id,
                    new_value={
                        "schema_version": fields.version,
                        "rules_version": rules.version,
                        "fields": len(fields.fields),
                        "filled": filled,
                        "proposed": proposed,
                        "seriousness": seriousness,
                    },
                    agent_details=details,
                ),
            )
        article.status = "cases_created" if result.output.cases else "no_case_found"
        record_event(
            db,
            Event(
                actor_type="agent",
                action="article.extracted",
                article_id=article_id,
                search_run_id=run_id,
                new_value={
                    "cases": len(result.output.cases),
                    "schema_version": fields.version,
                    "rules_version": rules.version,
                    "products_hash": products_hash(products),
                },
                agent_details=details,
            ),
        )
        db.commit()
