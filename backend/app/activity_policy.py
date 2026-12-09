"""Fields available to Activity log readers. Audit payloads stay internal."""

from typing import Literal

from sqlalchemy import String, case, cast, false, func, literal, or_, select
from sqlalchemy.sql.selectable import Subquery

from app.audit import Action
from app.duplicate_rules import article_pending, case_pending, clinical_visible
from app.models import (
    AuditEvent,
    Case,
    CaseDuplicateCandidate,
    CaseReport,
    DuplicateCandidate,
    DuplicateObligation,
    DuplicatePause,
    Source,
)

PROJECTION_VERSION = 2
Channel = Literal["activity", "export"]
Role = Literal["user", "superadmin"]

_ACTIONS = {
    "search": (
        Action.SEARCH_RUN_STARTED,
        Action.SEARCH_RUN_COMPLETED,
    ),
    "source": (Action.SOURCE_CONSULTED,),
    "article": (
        Action.ARTICLE_DISCOVERED,
        Action.ARTICLE_FETCHED,
        Action.ARTICLE_FETCH_FAILED,
        Action.ARTICLE_TEXT_EXTRACTED,
        Action.ARTICLE_TEXT_EXTRACTION_FAILED,
        Action.ARTICLE_SELECTED,
        Action.ARTICLE_DISCARDED,
    ),
    "screening": (Action.ARTICLE_SCREENED, Action.ARTICLE_SCREENING_FAILED),
    "extraction": (
        Action.ARTICLE_EXTRACTED,
        Action.ARTICLE_EXTRACTION_FAILED,
        Action.CASE_CREATED,
    ),
    "indexing": (
        Action.ARTICLE_INDEXED,
        Action.ARTICLE_INDEX_FAILED,
        Action.ARTICLE_INDEX_REQUEUED,
        Action.CASE_INDEXED,
        Action.CASE_INDEX_FAILED,
        Action.CASE_INDEX_REQUEUED,
    ),
    "duplicate": (
        Action.ARTICLE_DEDUP_CHECKED,
        Action.ARTICLE_DUPLICATE_DETECTED,
        Action.ARTICLE_DUPLICATE_CONFIRMED,
        Action.ARTICLE_DUPLICATE_DISMISSED,
        Action.CASE_DEDUP_CHECKED,
        Action.CASE_DEDUP_REQUEUED,
        Action.CASE_DUPLICATE_EXPLAINED,
        Action.CASE_EXPLANATION_REQUEUED,
        Action.CASE_DUPLICATE_DETECTED,
        Action.CASE_DUPLICATE_CONFIRMED,
        Action.CASE_DUPLICATE_DISMISSED,
        Action.DUPLICATE_DECIDED,
        Action.DUPLICATE_PAUSE_REQUESTED,
        Action.DUPLICATE_PAUSE_UPDATED,
        Action.CASE_DUPLICATE_EXCLUDED,
        Action.CASE_DUPLICATE_REVIEW_CLEARED,
    ),
    "clinical": (
        Action.CASE_DRAFT_SAVED,
        Action.CASE_APPROVED,
        Action.CASE_CLINICALLY_APPROVED,
        Action.CASE_REJECTED,
        Action.CASE_CLINICALLY_REJECTED,
    ),
    "report": (
        Action.CASE_REPORT_DOWNLOADED,
        Action.CASE_REPORT_GENERATED,
        Action.CASE_REPORT_ATTEMPT_FAILED,
        Action.CASE_REPORT_FAILED,
        Action.CASE_REPORT_REQUEUED,
    ),
    "notification": (Action.NOTIFICATION_READ, Action.NOTIFICATION_READ_ALL),
    "configuration": (
        Action.SOURCE_CREATED,
        Action.SOURCE_UPDATED,
        Action.PRODUCT_CREATED,
        Action.PRODUCT_UPDATED,
        Action.PRODUCT_DELETED,
        Action.SETTINGS_UPDATED,
    ),
    "session": (Action.SESSION_SIGNED_IN, Action.SESSION_SIGNED_OUT),
}

_ADMIN_CATEGORIES = {"configuration", "session"}
# Lifecycle details can reveal a different role's export activity. Default to internal.
INTERNAL_EXPORT_ACTIONS = {
    Action.EXPORT_REQUESTED,
    Action.EXPORT_CAPTURED,
    Action.EXPORT_PUBLISHED,
    Action.EXPORT_ATTEMPT_FAILED,
    Action.EXPORT_FAILED,
    Action.EXPORT_REQUEUED,
    Action.EXPORT_DOWNLOADED,
}
_WORK_CONTEXT = (
    *_ACTIONS["indexing"],
    Action.ARTICLE_DEDUP_CHECKED,
    Action.ARTICLE_DUPLICATE_DETECTED,
    Action.CASE_DEDUP_CHECKED,
    Action.CASE_DEDUP_REQUEUED,
    Action.CASE_DUPLICATE_DETECTED,
    Action.CASE_DUPLICATE_EXPLAINED,
    Action.CASE_EXPLANATION_REQUEUED,
)
_DECISIONS_WITH_STORED_REASON = (
    Action.CASE_CLINICALLY_REJECTED,
    Action.DUPLICATE_DECIDED,
)
_LEGACY_DECISIONS_WITH_AUDIT_REASON = (
    Action.ARTICLE_DUPLICATE_CONFIRMED,
    Action.ARTICLE_DUPLICATE_DISMISSED,
    Action.CASE_DUPLICATE_CONFIRMED,
    Action.CASE_DUPLICATE_DISMISSED,
    Action.CASE_APPROVED,
    Action.CASE_REJECTED,
)


def visible_obligation():
    obligation = DuplicateObligation
    pair = CaseDuplicateCandidate
    visible_case = (
        select(Case.id).where(Case.id == obligation.clinical_case_id, clinical_visible()).exists()
    )
    hidden_endpoint = (
        select(Case.id)
        .where(Case.id.in_((pair.case_low_id, pair.case_high_id)), ~clinical_visible())
        .correlate(pair)
        .exists()
    )
    visible_pair = (
        select(pair.id).where(pair.id == obligation.case_candidate_id, ~hidden_endpoint).exists()
    )
    return or_(obligation.article_candidate_id.is_not(None), visible_case, visible_pair)


def visible_pause():
    return (
        select(DuplicateObligation.id)
        .where(
            DuplicateObligation.pause_id == DuplicatePause.id,
            visible_obligation(),
        )
        .correlate(DuplicatePause)
        .exists()
    )


def projected_events(role: Role, channel: Channel) -> Subquery:
    """Build the authorized SQL surface on which consumers apply filters and counts."""
    categories = {
        action: category
        for category, actions in _ACTIONS.items()
        if category not in _ADMIN_CATEGORIES or (role == "superadmin" and channel == "activity")
        for action in actions
    }
    audit = AuditEvent
    notifications = audit.action.in_(_ACTIONS["notification"])
    visible_case = select(Case.id).where(Case.id == audit.case_id, clinical_visible()).exists()
    # A case event can expose its article only if its case is currently visible.
    # Duplicate pair endpoints and identifiers require a separate T23-aware projection.
    article_pair = DuplicateCandidate
    case_pair = CaseDuplicateCandidate
    pause = DuplicatePause
    source = Source
    pair_event = audit.action == Action.DUPLICATE_DECIDED
    article_match = (
        pair_event & (audit.entity_id == literal("article:") + cast(article_pair.id, String))
    ) | (
        (audit.action == Action.ARTICLE_DUPLICATE_DETECTED)
        & (audit.new_value["candidate_id"].astext == cast(article_pair.id, String))
        & audit.article_id.in_((article_pair.article_low_id, article_pair.article_high_id))
    )
    case_match = (
        pair_event & (audit.entity_id == literal("case:") + cast(case_pair.id, String))
    ) | (
        (audit.action == Action.CASE_DUPLICATE_DETECTED)
        & (audit.new_value["candidate_id"].astext == cast(case_pair.id, String))
        & audit.case_id.in_((case_pair.case_low_id, case_pair.case_high_id))
    )
    visible_case_pair = (
        select(Case.id)
        .where(Case.id.in_((case_pair.case_low_id, case_pair.case_high_id)), ~clinical_visible())
        .correlate(case_pair)
        .exists()
    )
    latest_report_state = (
        select(CaseReport.state)
        .where(CaseReport.case_id == audit.case_id)
        .order_by(CaseReport.version.desc())
        .limit(1)
        .correlate(audit)
        .scalar_subquery()
    )
    statement = (
        select(
            audit.id.label("id"),
            audit.occurred_at,
            audit.action,
            case(categories, value=audit.action).label("category"),
            audit.actor_type,
            audit.actor_role,
            case((visible_case, audit.case_id)).label("case_id"),
            case((audit.case_id.is_(None) | visible_case, audit.article_id)).label("article_id"),
            case(
                (
                    audit.action.in_(
                        _ACTIONS["search"]
                        + _ACTIONS["source"]
                        + _ACTIONS["article"]
                        + _ACTIONS["screening"]
                        + _ACTIONS["extraction"]
                    )
                    & (audit.case_id.is_(None) | visible_case),
                    audit.search_run_id,
                )
            ).label("execution_run_id"),
            case(
                (
                    audit.action.in_(_WORK_CONTEXT) & (audit.case_id.is_(None) | visible_case),
                    audit.search_run_id,
                ),
                (pause.id.is_not(None) & visible_pause(), pause.search_run_id),
                (
                    pair_event
                    & (
                        article_pair.id.is_not(None)
                        | (case_pair.id.is_not(None) & ~visible_case_pair)
                    ),
                    audit.search_run_id,
                ),
            ).label("work_context_run_id"),
            source.id.label("source_id"),
            case(
                (
                    audit.action.in_(_ACTIONS["screening"]),
                    func.substring(
                        audit.new_value["criteria_version"].astext,
                        r"^(v[1-9][0-9]{0,5})#[0-9a-f]{8}$",
                    ),
                ),
            ).label("criteria_release"),
            case(
                (
                    (audit.case_id.is_(None) | visible_case)
                    & audit.action.in_(
                        (
                            Action.ARTICLE_SCREENED,
                            Action.ARTICLE_SCREENING_FAILED,
                            Action.ARTICLE_EXTRACTED,
                            Action.ARTICLE_EXTRACTION_FAILED,
                            Action.CASE_CREATED,
                            Action.CASE_DUPLICATE_EXPLAINED,
                        )
                    ),
                    func.substring(
                        audit.agent_details["prompt_version"].astext,
                        r"^((?:screening|case_extraction|case_duplicate_explanation)@v[1-9][0-9]{0,5})#[0-9a-f]{8}$",
                    ),
                ),
            ).label("prompt_release"),
            case(
                (
                    audit.action == Action.ARTICLE_DEDUP_CHECKED,
                    func.substring(
                        audit.new_value["version"].astext,
                        r"^(article-(?:keys|dedup)-v[1-9][0-9]{0,5})$",
                    ),
                ),
            ).label("comparison_release"),
            case(
                (
                    (audit.case_id.is_(None) | visible_case)
                    & audit.action.in_(_ACTIONS["extraction"]),
                    audit.new_value["schema_version"].astext.regexp_match(
                        r"^case_schema#[0-9a-f]{8}$"
                    ),
                ),
                else_=False,
            ).label("schema_fingerprint_recorded"),
            case(
                (article_pair.id.is_not(None), "article"), (case_pair.id.is_not(None), "case")
            ).label("pair_level"),
            case(
                (~pair_event & article_pending(), article_pair.id),
                (~pair_event & ~visible_case_pair & case_pending(), case_pair.id),
            ).label("pending_pair_id"),
            case(
                (
                    (
                        audit.action.in_(_ACTIONS["report"])
                        | (audit.action == Action.CASE_CLINICALLY_APPROVED)
                    )
                    & visible_case
                    & latest_report_state.in_(("pending", "generating", "available", "failed")),
                    latest_report_state,
                )
            ).label("current_report_state"),
            article_pair.article_low_id.label("_article_low_id"),
            article_pair.article_high_id.label("_article_high_id"),
            case((~visible_case_pair, case_pair.case_low_id)).label("_case_low_id"),
            case((~visible_case_pair, case_pair.case_high_id)).label("_case_high_id"),
            case(
                (audit.action.in_(_DECISIONS_WITH_STORED_REASON), True),
                (
                    audit.action.in_(_LEGACY_DECISIONS_WITH_AUDIT_REASON),
                    audit.reason.is_not(None),
                ),
                else_=False,
            ).label("motivation_recorded"),
            case(
                (
                    pair_event & audit.new_value["outcome"].astext.in_(("confirmed", "dismissed")),
                    audit.new_value["outcome"].astext,
                ),
                (
                    (audit.action == Action.SEARCH_RUN_COMPLETED)
                    & (audit.reason == "No monitored products are configured"),
                    "no_products",
                ),
                (
                    (audit.action == Action.SEARCH_RUN_COMPLETED)
                    & audit.reason.startswith("The screening cannot start:"),
                    "configuration",
                ),
                (
                    (audit.action == Action.SEARCH_RUN_COMPLETED)
                    & (audit.reason == "No source could be consulted"),
                    "source_access",
                ),
                (
                    (audit.action == Action.SOURCE_CONSULTED)
                    & (audit.new_value["outcome"].astext == "ok")
                    & audit.new_value["error_count"].astext.regexp_match("^[1-9][0-9]*$"),
                    "partial",
                ),
                (
                    (audit.action == Action.SOURCE_CONSULTED)
                    & audit.new_value["outcome"].astext.in_(("ok", "failed")),
                    audit.new_value["outcome"].astext,
                ),
                (
                    (audit.action == Action.ARTICLE_SCREENED)
                    & audit.new_value["decision"].astext.in_(
                        ("relevant", "not_relevant", "excluded", "safety_information")
                    ),
                    audit.new_value["decision"].astext,
                ),
                (audit.action == Action.CASE_CLINICALLY_APPROVED, "approved"),
                (audit.action == Action.CASE_CLINICALLY_REJECTED, "excluded_rejected"),
                (audit.action == Action.CASE_DUPLICATE_EXCLUDED, "excluded_duplicate"),
                (audit.action == Action.CASE_REPORT_ATTEMPT_FAILED, "attempt_failed"),
                (
                    (audit.action == Action.CASE_REPORT_FAILED)
                    & (audit.new_value["state"].astext == "pending"),
                    "attempt_failed",
                ),
                (
                    (audit.action == Action.CASE_REPORT_FAILED)
                    & (audit.new_value["state"].astext == "failed"),
                    "failed",
                ),
                (audit.action == Action.CASE_REPORT_GENERATED, "published"),
                (audit.action == Action.CASE_REPORT_DOWNLOADED, "response_prepared"),
            ).label("result"),
        )
        .select_from(audit)
        .outerjoin(article_pair, article_match)
        .outerjoin(case_pair, case_match)
        .outerjoin(
            pause,
            audit.action.in_((Action.DUPLICATE_PAUSE_REQUESTED, Action.DUPLICATE_PAUSE_UPDATED))
            & (audit.entity_id == cast(pause.id, String)),
        )
        .outerjoin(
            source,
            (audit.action == Action.SOURCE_CONSULTED)
            & (audit.entity_id == cast(source.id, String)),
        )
        .where(audit.action.in_(categories), ~notifications | (audit.actor_role == role))
    )
    if role not in ("user", "superadmin") or channel not in ("activity", "export"):
        statement = statement.where(false())
    return statement.subquery("projected_activity_events")
