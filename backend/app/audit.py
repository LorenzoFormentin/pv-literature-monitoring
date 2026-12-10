"""Internal API of the append-only audit trail (plan 6.1 and 7.2).

Build an Event, pass it to record_event with the session that makes the change: both are committed
or rolled back together. The action catalogue is closed; later tickets extend it here.
"""

from enum import StrEnum
from typing import Annotated, Literal, NamedTuple, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator
from sqlalchemy.orm import Session

from app.models import AuditEvent


class Action(StrEnum):
    SEARCH_RUN_STARTED = "search_run.started"
    SEARCH_RUN_COMPLETED = "search_run.completed"
    SOURCE_CONSULTED = "source.consulted"
    SOURCE_CREATED = "source.created"
    SOURCE_UPDATED = "source.updated"
    PRODUCT_CREATED = "product.created"
    PRODUCT_UPDATED = "product.updated"
    PRODUCT_DELETED = "product.deleted"
    SETTINGS_UPDATED = "settings.updated"
    SESSION_SIGNED_IN = "session.signed_in"
    SESSION_SIGNED_OUT = "session.signed_out"
    ARTICLE_DISCOVERED = "article.discovered"
    ARTICLE_FETCHED = "article.fetched"
    ARTICLE_FETCH_FAILED = "article.fetch_failed"
    ARTICLE_TEXT_EXTRACTED = "article.text_extracted"
    ARTICLE_TEXT_EXTRACTION_FAILED = "article.text_extraction_failed"
    ARTICLE_SELECTED = "article.selected"
    ARTICLE_DISCARDED = "article.discarded"
    ARTICLE_SCREENED = "article.screened"
    ARTICLE_SCREENING_FAILED = "article.screening_failed"
    ARTICLE_EXTRACTED = "article.extracted"
    ARTICLE_EXTRACTION_FAILED = "article.extraction_failed"
    ARTICLE_DEDUP_CHECKED = "article.dedup_checked"
    ARTICLE_DUPLICATE_DETECTED = "article.duplicate_detected"
    ARTICLE_DUPLICATE_CONFIRMED = "article.duplicate_confirmed"
    ARTICLE_DUPLICATE_DISMISSED = "article.duplicate_dismissed"
    ARTICLE_INDEX_REQUEUED = "article.index_requeued"
    CASE_INDEX_REQUEUED = "case.index_requeued"
    ARTICLE_INDEXED = "article.indexed"
    ARTICLE_INDEX_FAILED = "article.index_failed"
    CASE_INDEXED = "case.indexed"
    CASE_INDEX_FAILED = "case.index_failed"
    CASE_CREATED = "case.created"
    CASE_DEDUP_CHECKED = "case.dedup_checked"
    CASE_DEDUP_REQUEUED = "case.dedup_requeued"
    CASE_DUPLICATE_EXPLAINED = "case.duplicate_explained"
    CASE_EXPLANATION_REQUEUED = "case.explanation_requeued"
    CASE_DUPLICATE_DETECTED = "case.duplicate_detected"
    CASE_DUPLICATE_CONFIRMED = "case.duplicate_confirmed"
    CASE_DUPLICATE_DISMISSED = "case.duplicate_dismissed"
    CASE_DRAFT_SAVED = "case.draft_saved"
    CASE_APPROVED = "case.approved"
    CASE_CLINICALLY_APPROVED = "case.clinically_approved"
    CASE_REJECTED = "case.rejected"
    CASE_CLINICALLY_REJECTED = "case.clinically_rejected"
    CASE_REPORT_DOWNLOADED = "case.report_downloaded"
    CASE_REPORT_GENERATED = "case.report_generated"
    CASE_REPORT_ATTEMPT_FAILED = "case.report_attempt_failed"
    CASE_REPORT_FAILED = "case.report_failed"
    CASE_REPORT_REQUEUED = "case.report_requeued"
    DUPLICATE_DECIDED = "duplicate.decided"
    DUPLICATE_PAUSE_REQUESTED = "duplicate.pause_requested"
    DUPLICATE_PAUSE_UPDATED = "duplicate.pause_updated"
    CASE_DUPLICATE_EXCLUDED = "case.duplicate_excluded"
    CASE_DUPLICATE_REVIEW_CLEARED = "case.duplicate_review_cleared"
    NOTIFICATION_READ = "notification.read"
    NOTIFICATION_READ_ALL = "notification.read_all"
    EXPORT_REQUESTED = "activity_export.requested"
    EXPORT_CAPTURED = "activity_export.captured"
    EXPORT_PUBLISHED = "activity_export.published"
    EXPORT_ATTEMPT_FAILED = "activity_export.attempt_failed"
    EXPORT_FAILED = "activity_export.failed"
    EXPORT_REQUEUED = "activity_export.requeued"
    EXPORT_DOWNLOADED = "activity_export.downloaded"


class SupportAction(StrEnum):
    "Internal delivery events, excluded from the Activity log API catalogue."

    SMTP_ACCEPTED = "support_ticket.smtp_accepted"
    SEND_UNCERTAIN = "support_ticket.send_uncertain"
    SEND_FAILED = "support_ticket.send_failed"
    SEND_ATTEMPTED = "support_ticket.send_attempted"
    RECOVERED = "support_ticket.recovered"
    CREATED = "support_ticket.created"


class Rule(NamedTuple):
    # "case": case_id + article_id. "article": article_id only. "other": neither, entity_id given.
    scope: Literal["case", "article", "other"] = "other"
    required: tuple[str, ...] = ()
    user_only: bool = False
    # Case status the action leads to; old_value must then carry the previous status.
    status: str | None = None


_SETTING = Rule(required=("new_value",), user_only=True)

RULES: dict[Action | SupportAction, Rule] = {
    Action.SEARCH_RUN_STARTED: Rule(required=("search_run_id", "new_value")),
    Action.SEARCH_RUN_COMPLETED: Rule(required=("search_run_id", "new_value")),
    Action.SOURCE_CONSULTED: Rule(required=("search_run_id", "new_value", "reason")),
    Action.SOURCE_CREATED: _SETTING,
    Action.SOURCE_UPDATED: Rule(required=("old_value", "new_value"), user_only=True),
    Action.PRODUCT_CREATED: _SETTING,
    Action.PRODUCT_UPDATED: Rule(required=("old_value", "new_value"), user_only=True),
    Action.PRODUCT_DELETED: Rule(required=("old_value",), user_only=True),
    Action.SETTINGS_UPDATED: Rule(required=("old_value", "new_value"), user_only=True),
    Action.SESSION_SIGNED_IN: Rule(user_only=True),
    Action.SESSION_SIGNED_OUT: Rule(user_only=True),
    # Found in a table of contents, not yet registered: entity_id is the article URL.
    Action.ARTICLE_DISCOVERED: Rule(required=("search_run_id", "new_value")),
    Action.ARTICLE_FETCHED: Rule("article", ("new_value",)),
    Action.ARTICLE_FETCH_FAILED: Rule("article", ("reason",)),
    Action.ARTICLE_TEXT_EXTRACTED: Rule("article", ("new_value",)),
    Action.ARTICLE_TEXT_EXTRACTION_FAILED: Rule("article", ("reason",)),
    Action.ARTICLE_SELECTED: Rule("article", ("new_value", "reason")),
    Action.ARTICLE_DISCARDED: Rule("article", ("reason",)),
    Action.ARTICLE_SCREENED: Rule("article", ("new_value", "reason", "llm")),
    # Not judged (never "excluded"): the reason says why, new_value the versions in force.
    Action.ARTICLE_SCREENING_FAILED: Rule("article", ("new_value", "reason")),
    # Counts and versions only, never the values of the fields: they can hold patient data and the
    # trail cannot be erased (ADR 0015). 0 cases is a successful extraction.
    Action.ARTICLE_EXTRACTED: Rule("article", ("new_value", "llm")),
    Action.ARTICLE_EXTRACTION_FAILED: Rule("article", ("new_value", "reason")),
    Action.ARTICLE_DEDUP_CHECKED: Rule("article", ("new_value",)),
    Action.ARTICLE_DUPLICATE_DETECTED: Rule("article", ("new_value",)),
    Action.ARTICLE_DUPLICATE_CONFIRMED: Rule("article", ("reason",), user_only=True),
    Action.ARTICLE_DUPLICATE_DISMISSED: Rule("article", ("reason",), user_only=True),
    Action.ARTICLE_INDEX_REQUEUED: Rule("article"),
    Action.CASE_INDEX_REQUEUED: Rule("case"),
    Action.ARTICLE_INDEXED: Rule("article"),
    Action.ARTICLE_INDEX_FAILED: Rule("article", ("reason",)),
    Action.CASE_INDEXED: Rule("case"),
    Action.CASE_INDEX_FAILED: Rule("case", ("reason",)),
    Action.CASE_CREATED: Rule("case", ("new_value",)),
    Action.CASE_DEDUP_CHECKED: Rule("case", ("new_value",)),
    Action.CASE_DEDUP_REQUEUED: Rule("case", ("new_value",)),
    Action.CASE_DUPLICATE_EXPLAINED: Rule("case", ("new_value",)),
    Action.CASE_EXPLANATION_REQUEUED: Rule("case", ("new_value",)),
    Action.CASE_DUPLICATE_DETECTED: Rule("case", ("new_value",)),
    Action.CASE_DUPLICATE_CONFIRMED: Rule(
        "case", ("reason",), user_only=True, status="excluded_duplicate"
    ),
    Action.CASE_DUPLICATE_DISMISSED: Rule(
        "case", ("reason",), user_only=True, status="to_be_reviewed"
    ),
    Action.CASE_DRAFT_SAVED: Rule("case", user_only=True, status="in_progress"),
    Action.CASE_APPROVED: Rule("case", ("reason",), user_only=True, status="approved"),
    Action.CASE_CLINICALLY_APPROVED: Rule("case", user_only=True, status="approved"),
    Action.CASE_REJECTED: Rule("case", ("reason",), user_only=True, status="excluded_rejected"),
    Action.CASE_CLINICALLY_REJECTED: Rule("case", user_only=True, status="excluded_rejected"),
    Action.DUPLICATE_DECIDED: Rule(required=("new_value",), user_only=True),
    Action.DUPLICATE_PAUSE_REQUESTED: Rule(required=("new_value",)),
    Action.DUPLICATE_PAUSE_UPDATED: Rule(required=("new_value",)),
    Action.CASE_DUPLICATE_EXCLUDED: Rule(
        "case", ("new_value",), user_only=True, status="excluded_duplicate"
    ),
    Action.CASE_DUPLICATE_REVIEW_CLEARED: Rule("case", ("new_value",)),
    Action.CASE_REPORT_DOWNLOADED: Rule("case", ("new_value",), user_only=True),
    Action.CASE_REPORT_GENERATED: Rule("case", ("new_value",)),
    Action.CASE_REPORT_ATTEMPT_FAILED: Rule("case", ("new_value",)),
    Action.CASE_REPORT_FAILED: Rule("case", ("new_value",)),
    Action.CASE_REPORT_REQUEUED: Rule("case", ("new_value",)),
    Action.NOTIFICATION_READ: Rule(required=("new_value",), user_only=True),
    Action.NOTIFICATION_READ_ALL: Rule(required=("new_value",), user_only=True),
    SupportAction.SMTP_ACCEPTED: Rule(required=("new_value",)),
    SupportAction.SEND_UNCERTAIN: Rule(required=("new_value",)),
    SupportAction.SEND_FAILED: Rule(required=("new_value",)),
    SupportAction.SEND_ATTEMPTED: Rule(required=("new_value",)),
    SupportAction.RECOVERED: Rule(required=("new_value",)),
    SupportAction.CREATED: Rule(required=("new_value",), user_only=True),
    Action.EXPORT_REQUESTED: Rule(required=("new_value",), user_only=True),
    Action.EXPORT_CAPTURED: Rule(required=("new_value",)),
    Action.EXPORT_PUBLISHED: Rule(required=("new_value",)),
    Action.EXPORT_ATTEMPT_FAILED: Rule(required=("new_value",)),
    Action.EXPORT_FAILED: Rule(required=("new_value",)),
    Action.EXPORT_REQUEUED: Rule(required=("new_value",)),
    Action.EXPORT_DOWNLOADED: Rule(required=("new_value",), user_only=True),
}

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AgentDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: NonBlank | None = None
    prompt_version: NonBlank | None = None
    input_hash: NonBlank | None = None
    output_hash: NonBlank | None = None
    duration_ms: int | None = None
    outcome: NonBlank | None = None
    # Optional since T28 (ADR 0030): tokens reported by the service for one AI call, so the cost
    # per article can be measured. Older events have none. Projections (ADR 0025) never read them.
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actor_type: Literal["agent", "user", "system"]
    actor_role: Literal["user", "superadmin"] | None = None
    action: Action | SupportAction
    entity_id: NonBlank | None = None
    case_id: int | None = None
    article_id: int | None = None
    search_run_id: int | None = None
    old_value: dict[str, JsonValue] | None = None
    new_value: dict[str, JsonValue] | None = None
    reason: NonBlank | None = None
    agent_details: AgentDetails | None = None

    @model_validator(mode="after")
    def check_rules(self) -> Self:
        rule = RULES[self.action]
        errors = []
        if (self.actor_type == "user") != (self.actor_role is not None):
            errors.append("actor_role is required for users and only for them")
        if self.actor_type == "agent" and self.search_run_id is None:
            errors.append("agent events require search_run_id")
        if rule.user_only and self.actor_type != "user":
            errors.append("this action can only be performed by a user")

        if (self.case_id is not None) != (rule.scope == "case"):
            errors.append("case_id is required for case actions and only for them")
        if (self.article_id is not None) != (rule.scope != "other"):
            errors.append("article_id is required for case and article actions and only for them")
        if rule.scope == "other" and self.entity_id is None:
            errors.append("entity_id is required")
        if rule.scope != "other" and self.entity_id is not None:
            errors.append("entity_id is derived from case_id or article_id")

        for name in rule.required:
            if name == "llm":
                details = self.agent_details
                if not (details and details.model and details.prompt_version):
                    errors.append("agent_details.model and .prompt_version are required")
            elif getattr(self, name) in (None, {}):
                errors.append(f"{name} is required")

        if rule.status:
            if not (self.old_value and self.old_value.get("status")):
                errors.append("old_value.status is required")
            if not (self.new_value and self.new_value.get("status") == rule.status):
                errors.append(f"new_value.status must be {rule.status}")

        if errors:
            raise ValueError(f"{self.action}: " + "; ".join(errors))
        return self


def record_event(session: Session, event: Event) -> AuditEvent:
    """Add the event to the caller's transaction and flush it. Does not commit."""
    data = event.model_dump(mode="json", exclude={"entity_id", "agent_details"})
    scope = RULES[event.action].scope
    entity_id = {"case": event.case_id, "article": event.article_id, "other": event.entity_id}[
        scope
    ]
    row = AuditEvent(
        **data,
        entity_type=event.action.split(".")[0],
        entity_id=str(entity_id),
        agent_details=event.agent_details.model_dump(exclude_none=True)
        if event.agent_details
        else None,
    )
    session.add(row)
    session.flush()
    return row
