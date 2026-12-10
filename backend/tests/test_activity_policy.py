from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.activity_policy import INTERNAL_EXPORT_ACTIONS, Channel, Role, projected_events
from app.activity_provenance import resource_origins
from app.audit import Action, Event, record_event
from app.models import Article, SearchRun
from tests.test_postgres import new_case

SECRET = "T26 synthetic sensitive sentinel"


def test_catalog_is_explicit() -> None:
    from app.activity_policy import _ACTIONS

    actions = [action for actions in _ACTIONS.values() for action in actions]
    assert len(actions) == len(set(actions))
    assert set(actions).isdisjoint(INTERNAL_EXPORT_ACTIONS)
    assert set(actions) | INTERNAL_EXPORT_ACTIONS == set(Action)


def test_case_origin_preserves_conflicting_evidence(
    activity_engines: tuple[Engine, Engine],
) -> None:
    with Session(activity_engines[1]) as db:
        finished_at = datetime.now(UTC)
        discovered = SearchRun(trigger="manual", outcome="succeeded", finished_at=finished_at)
        processed = SearchRun(trigger="manual", outcome="succeeded", finished_at=finished_at)
        db.add_all((discovered, processed))
        db.flush()
        case = new_case(db)
        db.get_one(Article, case.article_id).search_run_id = discovered.id

        def created(run_id: int) -> None:
            record_event(
                db,
                Event(
                    actor_type="agent",
                    action="case.created",
                    search_run_id=run_id,
                    case_id=case.id,
                    article_id=case.article_id,
                    new_value={"status": case.status},
                ),
            )

        created(processed.id)
        origins = resource_origins(db, case_ids={case.id}, article_ids={case.article_id})
        assert origins["article", case.article_id].run_id == discovered.id
        assert origins["case", case.id].run_id == processed.id
        created(discovered.id)
        origins = resource_origins(db, case_ids={case.id}, article_ids={case.article_id})
        assert origins["case", case.id].kind == "unknown"
        assert origins["case", case.id].run_id is None
        case.status = "excluded_duplicate"
        assert ("case", case.id) not in resource_origins(db, case_ids={case.id}, article_ids=set())


@pytest.mark.parametrize(
    ("role", "channel", "admin_visible"),
    [
        ("user", "activity", False),
        ("user", "export", False),
        ("superadmin", "activity", True),
        ("superadmin", "export", False),
    ],
)
def test_filters_only_see_projected_rows_and_fields(
    activity_engines: tuple[Engine, Engine], role: Role, channel: Channel, admin_visible: bool
) -> None:
    other_role = "superadmin" if role == "user" else "user"
    with Session(activity_engines[1]) as db:
        rejected = new_case(db)
        rejected.status = "excluded_rejected"
        rejected.rejection_reason = SECRET
        admin = record_event(
            db,
            Event(
                actor_type="user",
                actor_role="superadmin",
                action="session.signed_in",
                entity_id=SECRET,
            ),
        )
        rejection = record_event(
            db,
            Event(
                actor_type="user",
                actor_role=role,
                action="case.rejected",
                case_id=rejected.id,
                article_id=rejected.article_id,
                old_value={"status": "in_progress"},
                new_value={"status": "excluded_rejected", "extra": SECRET},
                reason=SECRET,
            ),
        )
        reads = [
            record_event(
                db,
                Event(
                    actor_type="user",
                    actor_role=actor_role,
                    action="notification.read",
                    entity_id=SECRET,
                    new_value={"notification_ids": [123]},
                ),
            )
            for actor_role in (role, other_role)
        ]
        events = projected_events(role, channel)
        ids = [admin.id, rejection.id, *(read.id for read in reads)]
        rows = {row.id: row for row in db.execute(select(events).where(events.c.id.in_(ids)))}
        assert set(rows) == {rejection.id, reads[0].id} | ({admin.id} if admin_visible else set())
        assert rows[rejection.id].motivation_recorded
        assert rows[rejection.id].execution_run_id is None
        assert not db.execute(
            select(events).where(events.c.id.in_(ids), events.c.case_id == rejected.id)
        ).all()
        assert not db.execute(
            select(events).where(events.c.id.in_(ids), events.c.article_id == rejected.article_id)
        ).all()
        assert SECRET not in repr(rows)
        assert not {"old_value", "new_value", "reason", "entity_id", "agent_details"} & set(
            events.c.keys()
        )


def test_token_counts_do_not_change_the_projection(activity_engines: tuple[Engine, Engine]) -> None:
    """T28 (ADR 0030): the optional tokens in agent_details are never projected (ADR 0025)."""
    with Session(activity_engines[1]) as db:
        run = SearchRun(trigger="manual", outcome="succeeded", finished_at=datetime.now(UTC))
        db.add(run)
        db.flush()
        case = new_case(db)

        def screened(**tokens: int) -> int:
            return record_event(
                db,
                Event(
                    actor_type="agent",
                    action="article.screened",
                    article_id=case.article_id,
                    search_run_id=run.id,
                    new_value={"relevant": True, "criteria_version": "v1#00000000"},
                    reason="synthetic",
                    agent_details={
                        "model": "fake-llm",
                        "prompt_version": "screening@v2#00000000",
                        "outcome": "succeeded",
                        **tokens,
                    },
                ),
            ).id

        before = screened()
        after = screened(input_tokens=987654, output_tokens=4321)
        for role, channel in (("superadmin", "activity"), ("user", "export")):
            events = projected_events(role, channel)
            rows = {
                row.id: row._asdict()
                for row in db.execute(select(events).where(events.c.id.in_((before, after))))
            }
            assert not any("token" in column for column in events.c.keys())
            if role == "superadmin":  # the Activity log shows agent events to the super admin
                assert set(rows) == {before, after}
            if rows:
                ignored = {"id", "occurred_at", "created_at"}
                same = [{k: v for k, v in row.items() if k not in ignored} for row in rows.values()]
                assert same[0] == same[1]
                assert "987654" not in repr(rows) and "4321" not in repr(rows)
