from typing import Any

import pytest
from pydantic import ValidationError

from app.audit import RULES, Action, Event, SupportAction

REJECT: dict[str, Any] = {
    "actor_type": "user",
    "actor_role": "user",
    "action": "case.rejected",
    "case_id": 1,
    "article_id": 2,
    "old_value": {"status": "to_be_reviewed"},
    "new_value": {"status": "excluded_rejected"},
    "reason": "Not an adverse event",
}


def test_every_action_has_a_rule() -> None:
    assert set(RULES) == set(Action) | set(SupportAction)


def test_valid_rejection() -> None:
    assert Event(**REJECT).action is Action.CASE_REJECTED


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"reason": None}, "reason is required"),
        ({"reason": " \n\t"}, "reason"),
        ({"actor_role": None}, "actor_role"),
        ({"actor_type": "system", "actor_role": None}, "only be performed by a user"),
        ({"case_id": None}, "case_id is required"),
        ({"article_id": None}, "article_id is required"),
        ({"old_value": None}, "old_value.status"),
        ({"new_value": {"status": "approved"}}, "new_value.status"),
        ({"action": "case.invented"}, "action"),
    ],
)
def test_invalid_rejection(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Event(**REJECT | change)


def test_agent_screening_requires_run_model_and_prompt_version() -> None:
    screening: dict[str, Any] = {
        "actor_type": "agent",
        "action": "article.screened",
        "article_id": 2,
        "search_run_id": 3,
        "new_value": {"relevant": False},
        "reason": "No adverse event described",
        "agent_details": {"model": "m", "prompt_version": "v1"},
    }
    Event(**screening)
    with pytest.raises(ValidationError, match="search_run_id"):
        Event(**screening | {"search_run_id": None})
    with pytest.raises(ValidationError, match="prompt_version"):
        Event(**screening | {"agent_details": {"model": "m"}})


def test_token_counts_are_optional_and_older_events_stay_valid() -> None:
    """T28 (ADR 0030): tokens are optional; an event written before T28 validates unchanged."""
    from app.audit import AgentDetails

    old = {"model": "m", "prompt_version": "v1", "duration_ms": 5, "outcome": "succeeded"}
    assert AgentDetails.model_validate(old).model_dump(exclude_none=True) == old
    with_tokens = old | {"input_tokens": 1200, "output_tokens": 80}
    assert AgentDetails.model_validate(with_tokens).model_dump(exclude_none=True) == with_tokens
    for bad in ({"input_tokens": -1}, {"output_tokens": "many"}, {"total_tokens": 3}):
        with pytest.raises(ValidationError):
            AgentDetails.model_validate(old | bad)


def test_discarded_article_requires_a_reason() -> None:
    with pytest.raises(ValidationError, match="reason is required"):
        Event(actor_type="agent", action="article.discarded", article_id=1, search_run_id=1)


def test_failed_fetch_requires_a_reason_and_an_article() -> None:
    failed: dict[str, Any] = {
        "actor_type": "agent",
        "action": "article.fetch_failed",
        "article_id": 1,
        "search_run_id": 1,
        "reason": "502 Download failed",
    }
    assert Event(**failed).action is Action.ARTICLE_FETCH_FAILED
    with pytest.raises(ValidationError, match="reason is required"):
        Event(**failed | {"reason": None})
    with pytest.raises(ValidationError, match="article_id is required"):
        Event(**failed | {"article_id": None})


def test_a_screening_that_failed_names_its_reason_and_versions() -> None:
    failed: dict[str, Any] = {
        "actor_type": "agent",
        "action": "article.screening_failed",
        "article_id": 1,
        "search_run_id": 1,
        "reason": "filtered: content filter",
        "new_value": {"criteria_version": "v1#abc"},
    }
    assert Event(**failed).action is Action.ARTICLE_SCREENING_FAILED
    for missing in ("reason", "new_value"):
        with pytest.raises(ValidationError, match=f"{missing} is required"):
            Event(**failed | {missing: None})


def test_extraction_events_carry_versions_and_never_values() -> None:
    extracted: dict[str, Any] = {
        "actor_type": "agent",
        "action": "article.extracted",
        "article_id": 1,
        "search_run_id": 1,
        "new_value": {"cases": 0, "schema_version": "case_schema#abc"},
        "agent_details": {"model": "m", "prompt_version": "case_extraction@v1#abc"},
    }
    assert Event(**extracted).action is Action.ARTICLE_EXTRACTED
    with pytest.raises(ValidationError, match="prompt_version"):
        Event(**extracted | {"agent_details": {"model": "m"}})
    with pytest.raises(ValidationError, match="new_value is required"):
        Event(**extracted | {"new_value": None})

    failed: dict[str, Any] = {
        "actor_type": "agent",
        "action": "article.extraction_failed",
        "article_id": 1,
        "search_run_id": 1,
        "reason": "too_long: 10 characters, limit 5",
        "new_value": {"schema_version": "case_schema#abc"},
    }
    assert Event(**failed).action is Action.ARTICLE_EXTRACTION_FAILED
    for missing in ("reason", "new_value"):
        with pytest.raises(ValidationError, match=f"{missing} is required"):
            Event(**failed | {missing: None})
