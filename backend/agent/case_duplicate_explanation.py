"""Generate an evidence-grounded explanation independently of case detection."""

import json
import re
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from celery.exceptions import SoftTimeLimitExceeded
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from agent.case_dedup import audit
from agent.indexing import LEASE, RETRY_DELAY
from agent.prompt_registry import load_prompt
from agent.providers import LLMError, LLMOutput, LLMProvider, Outcome
from app.audit import Action, AgentDetails
from app.models import Case, CaseDuplicateEvidence, CaseDuplicateExplanation

MAX_ATTEMPTS = 2
LABELS = {
    "active_substance": "Active substance",
    "reported_term": "Reported event",
    "patient_age": "Age",
    "patient_sex": "Sex",
    "event_onset": "Event onset",
    "semantic": "Case summary",
}
PHRASES = {
    "agreement": "agrees under the comparison rule",
    "partial": "partially agrees under the comparison rule",
    "discordance": "differs under the comparison rule",
    "gap": "could not be compared",
}


class ExplanationOutput(LLMOutput):
    max_output_tokens = 512
    retry_in_provider = False
    references: list[
        Literal[
            "active_substance",
            "reported_term",
            "patient_age",
            "patient_sex",
            "event_onset",
            "semantic",
        ]
    ] = Field(min_length=1, max_length=len(LABELS))


def explanation_input(details: dict) -> dict:
    parameters = details["parameters"]
    return {
        code: {
            "outcome": parameters[code]["outcome"],
            "similarity": parameters[code]["similarity"],
            "contribution": parameters[code]["contribution"],
            "states": parameters[code]["states"],
        }
        for code in LABELS
        if parameters[code]["weight"] > 0
    }


def render_explanation(output: ExplanationOutput, evidence: dict) -> str:
    references = output.references
    if len(set(references)) != len(references) or any(ref not in evidence for ref in references):
        raise ValueError("Invalid explanation references")
    if {evidence[ref]["outcome"] for ref in references} != {
        item["outcome"] for item in evidence.values()
    }:
        raise ValueError("Explanation omits available outcomes")
    # Model ordering is advisory. Every gap, discordance and partial finding is shown.
    ordered = references + [
        ref
        for ref, item in evidence.items()
        if ref not in references and item["outcome"] != "agreement"
    ]
    return " ".join(f"{LABELS[ref]} {PHRASES[evidence[ref]['outcome']]}." for ref in ordered)


def explanation_event(db, job, evidence, action, info=None):
    origin = db.get_one(Case, evidence.origin_case_id)
    audit(
        db,
        action,
        origin.id,
        origin.article_id,
        evidence.search_run_id,
        {
            "evidence_id": evidence.id,
            "explanation_id": job.id,
            "outcome": job.outcome,
            "prompt_version": job.prompt_version,
            "attempts": job.attempts,
        },
        agent_details=info,
    )


def process_explanation(session, provider: LLMProvider) -> bool:
    now = datetime.now(UTC)
    lease = uuid4().hex
    with session() as db:
        item = db.execute(
            select(CaseDuplicateExplanation, CaseDuplicateEvidence)
            .join(CaseDuplicateEvidence)
            .where(
                CaseDuplicateExplanation.completed_at.is_(None),
                CaseDuplicateExplanation.available_at <= now,
            )
            .order_by(CaseDuplicateExplanation.available_at, CaseDuplicateExplanation.id)
            .limit(1)
            .with_for_update(of=CaseDuplicateExplanation, skip_locked=True)
        ).one_or_none()
        if item is None:
            return False
        job, evidence = item
        if job.attempts >= MAX_ATTEMPTS:
            job.completed_at = now
            job.lease = None
            job.outcome = "attempts_exhausted"
            explanation_event(db, job, evidence, Action.CASE_DUPLICATE_EXPLAINED)
            db.commit()
            return True
        job_id, version = job.id, job.prompt_version
        payload = explanation_input(evidence.details)
        job.attempts += 1
        job.lease = lease
        job.available_at = now + LEASE
        job.outcome = "reserved"
        db.commit()

    explanation, info, references = None, None, None
    outcome = "prompt_unavailable"
    try:
        # Keep the exact released prompt addressable by a job across worker releases.
        release = re.fullmatch(
            r"case_duplicate_explanation@v([1-9][0-9]{0,8})#[0-9a-f]{8}", version
        )
        if release:
            prompt = load_prompt("case_duplicate_explanation", int(release[1])).render()
            if prompt.version == version:
                result = provider.generate(prompt, json.dumps(payload), ExplanationOutput)
                info = result.agent_details(Outcome.SUCCEEDED)
                explanation = render_explanation(result.output, payload)
                references = result.output.references
                outcome = "succeeded"
    except LLMError as error:
        outcome, info = error.outcome.value, error.agent_details
    except ValueError:
        outcome = "invalid_output"
        if info is not None:
            info.outcome = outcome
    except OSError:
        outcome = "prompt_unavailable"
    except SoftTimeLimitExceeded:
        outcome = "time_limit"

    now = datetime.now(UTC)
    with session() as db:
        job = db.scalar(
            select(CaseDuplicateExplanation)
            .where(
                CaseDuplicateExplanation.id == job_id,
                CaseDuplicateExplanation.lease == lease,
                CaseDuplicateExplanation.available_at > func.clock_timestamp(),
            )
            .with_for_update()
        )
        if job is None or job.available_at <= datetime.now(UTC):
            return True
        expires_at = job.available_at
        job.outcome = outcome
        job.lease = None
        job.explanation = explanation
        if info is not None:
            job.metadata_details = {
                **info.model_dump(exclude_none=True),
                "references": references,
            }
        retry = outcome in {"unavailable", "time_limit", "invalid_output", "incomplete"}
        if retry and job.attempts < MAX_ATTEMPTS:
            job.available_at = now + RETRY_DELAY
        else:
            job.completed_at = now
        evidence = db.get_one(CaseDuplicateEvidence, job.evidence_id)
        explanation_event(
            db,
            job,
            evidence,
            Action.CASE_DUPLICATE_EXPLAINED,
            info or AgentDetails(outcome=outcome, prompt_version=version),
        )
        if db.scalar(select(func.clock_timestamp())) >= expires_at:
            db.rollback()
            return True
        db.commit()
    return True


def requeue_explanation(db, explanation_id: int, prompt_number: int | None = None) -> None:
    job = db.get(CaseDuplicateExplanation, explanation_id, with_for_update=True)
    if job is None:
        raise ValueError("An existing explanation job is required")
    if prompt_number is not None:
        try:
            version = load_prompt("case_duplicate_explanation", prompt_number).version
        except OSError:
            raise ValueError("An existing prompt version is required") from None
        if version != job.prompt_version:
            new_id = db.scalar(
                insert(CaseDuplicateExplanation)
                .values(evidence_id=job.evidence_id, prompt_version=version)
                .on_conflict_do_nothing(constraint="uq_case_duplicate_explanation")
                .returning(CaseDuplicateExplanation.id)
            )
            if new_id is not None:
                explanation_event(
                    db,
                    db.get_one(CaseDuplicateExplanation, new_id),
                    db.get_one(CaseDuplicateEvidence, job.evidence_id),
                    Action.CASE_EXPLANATION_REQUEUED,
                )
            return
    if job.explanation is not None:
        raise ValueError("The explanation has already succeeded")
    now = datetime.now(UTC)
    if job.lease is not None and job.available_at > now:
        raise ValueError("The explanation is reserved; requeue after the lease expires")
    job.attempts = 0
    job.lease = None
    job.completed_at = None
    job.available_at = now
    job.outcome = "pending"
    evidence = db.get_one(CaseDuplicateEvidence, job.evidence_id)
    explanation_event(db, job, evidence, Action.CASE_EXPLANATION_REQUEUED)
