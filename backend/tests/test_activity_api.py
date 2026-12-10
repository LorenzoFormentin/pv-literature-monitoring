from contextlib import contextmanager
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app import activity_routes, auth, case_routes
from app.audit import Event, record_event
from app.clinical_decisions import Approval, approve_case
from app.config import Settings
from app.main import app
from app.models import (
    Article,
    CaseDuplicateCandidate,
    DuplicateCandidate,
    DuplicateDecision,
    DuplicateObligation,
    DuplicatePause,
    IndexingJob,
    SearchRun,
)
from tests.test_activity_policy import SECRET
from tests.test_postgres import new_case


def test_activity_acl(activity_engines: tuple[Engine, Engine]) -> None:
    owner, application = activity_engines
    with owner.connect() as db:
        owner_name = db.scalar(text("select current_user"))
        triggers = db.execute(
            text("""
            select tgname, tgenabled from pg_trigger
            where tgrelid = 'audit_events'::regclass and not tgisinternal
        """)
        ).all()
        assert dict(triggers) == {
            "audit_events_stamp": "O",
            "audit_events_no_change": "O",
            "audit_events_no_truncate": "O",
        }
    with application.connect() as db:
        assert db.execute(
            text("""
            select pg_has_role(current_user, :owner_name, 'MEMBER'),
                   has_table_privilege('audit_events', 'SELECT'),
                   has_table_privilege('audit_events', 'INSERT'),
                   has_table_privilege('audit_events', 'UPDATE'),
                   has_table_privilege('audit_events', 'DELETE'),
                   has_table_privilege('audit_events', 'TRUNCATE')
        """),
            {"owner_name": owner_name},
        ).one() == (False, True, True, False, False, False)


def test_activity_endpoints(
    activity_engines: tuple[Engine, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEMO_PASSPHRASE", "activity-test")
    monkeypatch.setenv("JWT_SECRET", "synthetic-activity-signing-secret-for-tests")
    with Session(activity_engines[1]) as db:

        @contextmanager
        def db_session():
            yield db

        monkeypatch.setattr(activity_routes, "get_session", db_session)
        monkeypatch.setattr(case_routes, "get_session", db_session)
        monkeypatch.setattr(auth, "get_session", db_session)
        monkeypatch.setattr(auth, "_audit", lambda *_: None)
        first = new_case(db)
        second = new_case(db)
        third = new_case(db)
        excluded = new_case(db)
        excluded.status = "excluded_duplicate"
        second.status = "excluded_rejected"
        second.rejection_reason = SECRET
        moment = datetime.now(UTC)
        runs = [
            SearchRun(
                trigger="scheduled", started_at=moment, finished_at=moment, outcome="succeeded"
            )
            for _ in range(2)
        ]
        db.add_all(runs)
        db.flush()
        for item, run in zip((first, second), runs, strict=True):
            db.get_one(Article, item.article_id).search_run_id = run.id
        selected_source = db.get_one(Article, first.article_id).source_id
        unrecorded_source = db.get_one(Article, second.article_id).source_id
        runs[0].source_ids = [selected_source, unrecorded_source]
        runs[0].counts = {"sources": 2, "awaiting_screening": 1}
        db.add(IndexingJob(article_id=first.article_id, search_run_id=runs[0].id))
        record_event(
            db,
            Event(
                actor_type="agent",
                action="source.consulted",
                entity_id=str(selected_source),
                search_run_id=runs[0].id,
                reason=SECRET,
                new_value={"outcome": "ok", "error_count": 1, "errors": [SECRET]},
            ),
        )
        pair = DuplicateCandidate(
            article_low_id=first.article_id,
            article_high_id=second.article_id,
            origin_article_id=second.article_id,
            search_run_id=runs[1].id,
            evidence={"secret": SECRET},
        )
        db.add(pair)
        db.flush()
        pause = DuplicatePause(
            article_id=first.article_id,
            search_run_id=runs[0].id,
            kind="duplicate",
            state="waiting",
        )
        db.add(pause)
        db.flush()
        db.add(DuplicateObligation(pause_id=pause.id, article_candidate_id=pair.id, cycle=1))
        db.add(IndexingJob(case_id=second.id, search_run_id=runs[0].id))
        runs[1].outcome = "failed"
        record_event(
            db,
            Event(
                actor_type="system",
                action="search_run.completed",
                entity_id=str(runs[1].id),
                search_run_id=runs[1].id,
                reason=f"The screening cannot start: {SECRET}",
                new_value={"outcome": "failed"},
            ),
        )
        case_pair = CaseDuplicateCandidate(
            case_low_id=first.id,
            case_high_id=third.id,
            origin_case_id=third.id,
            search_run_id=runs[1].id,
        )
        db.add(case_pair)
        db.flush()
        db.add(
            DuplicateDecision(
                case_candidate_id=case_pair.id,
                cycle=1,
                outcome="dismissed",
                justification=SECRET,
                actor_role="user",
                provenance="test",
                idempotency_key="t26-case-pair",
                request_hash="synthetic",
                review_version="duplicate-review-v2",
                manifest={},
                rule_version="synthetic",
            )
        )
        for item, run in zip((first, third), runs, strict=True):
            record_event(
                db,
                Event(
                    actor_type="agent",
                    action="case.created",
                    search_run_id=run.id,
                    case_id=item.id,
                    article_id=item.article_id,
                    new_value={"status": "to_be_reviewed"},
                ),
            )
        first.synthetic_fixture = True
        approval = Approval(expected_version=0, justification=SECRET, attested=True)
        settings = Settings(synthetic_clinical_approval_enabled=True)
        with pytest.raises(HTTPException) as attestation, db.begin_nested():
            approve_case(db, first.id, "user", "t26-approval", approval, settings)
        approval = approval.model_copy(
            update={"coverage_token": attestation.value.detail["coverage_token"]}
        )
        approve_case(db, first.id, "user", "t26-approval", approval, settings)
        record_event(
            db,
            Event(
                actor_type="user",
                actor_role="user",
                action="duplicate.decided",
                entity_id=f"case:{case_pair.id}",
                search_run_id=runs[1].id,
                new_value={"outcome": "dismissed"},
            ),
        )
        record_event(
            db,
            Event(
                actor_type="system",
                action="case.report_requeued",
                case_id=first.id,
                article_id=first.article_id,
                new_value={"report_id": 123},
            ),
        )
        record_event(
            db,
            Event(
                actor_type="system",
                action="case.duplicate_review_cleared",
                case_id=excluded.id,
                article_id=excluded.article_id,
                new_value={"secret": SECRET},
            ),
        )
        record_event(
            db,
            Event(
                actor_type="user",
                actor_role="user",
                action="duplicate.decided",
                entity_id=f"article:{pair.id}",
                search_run_id=runs[1].id,
                new_value={"outcome": "dismissed", "secret": SECRET},
            ),
        )
        record_event(
            db,
            Event(
                actor_type="user",
                actor_role="user",
                action="case.rejected",
                case_id=second.id,
                article_id=second.article_id,
                reason=SECRET,
                old_value={"status": "in_progress"},
                new_value={"status": "excluded_rejected"},
            ),
        )
        record_event(
            db,
            Event(
                actor_type="user",
                actor_role="superadmin",
                action="session.signed_in",
                entity_id=SECRET,
            ),
        )
        with TestClient(app) as user, TestClient(app) as administrator:
            assert user.get("/activity-log").status_code == 401
            for client, role in ((user, "user"), (administrator, "superadmin")):
                assert client.post(
                    "/auth/login", json={"passphrase": "activity-test", "role": role}
                ).is_success
            result = user.get("/activity-log", params={"limit": 1})
            assert result.status_code == 200, result.text
            assert result.headers["cache-control"] == "private, no-store"
            token = result.json()["next_cursor"]
            assert token
            assert (
                administrator.get("/activity-log", params={"limit": 1, "cursor": token}).status_code
                == 422
            )
            assert (
                user.get(
                    "/activity-log", params={"limit": 1, "cursor": token, "q": "case"}
                ).status_code
                == 422
            )
            assert (
                user.get("/activity-log", params={"limit": 1, "cursor": "x" + token}).status_code
                == 422
            )
            next_page = user.get("/activity-log", params={"limit": 1, "cursor": token}).json()
            assert next_page["items"][0]["reference"] != result.json()["items"][0]["reference"]
            all_rows = user.get("/activity-log", params={"start": moment.isoformat()}).json()[
                "items"
            ]
            assert {row["run_id"] for row in all_rows if row["kind"] == "run"} == {
                run.id for run in runs
            }
            assert sum(row["action"] == "duplicate.decided" for row in all_rows) == 2
            assert len({row["reference"] for row in all_rows}) == len(all_rows)
            assert not user.get("/activity-log", params={"q": SECRET}).json()["items"]
            assert not user.get("/activity-log", params={"category": "session"}).json()["items"]
            assert (
                len(
                    administrator.get(
                        "/activity-log",
                        params={
                            "action": "session.signed_in",
                            "start": moment.isoformat(),
                        },
                    ).json()["items"]
                )
                == 1
            )
            # The summary of the page: search runs and operator interventions only (ADR 0034).
            for client in (user, administrator):
                listed = client.get(
                    "/activity-log", params={"summary": True, "start": moment.isoformat()}
                ).json()
                assert {row["actor_type"] for row in listed["items"] if row["kind"] == "event"} <= {
                    "user"
                }
                assert {row["category"] for row in listed["items"]} <= {
                    "search",
                    "clinical",
                    "duplicate",
                    "configuration",
                }
                assert {row["id"] for row in listed["runs"]} == {run.id for run in runs}
            assert not user.get(
                "/activity-log",
                params={
                    "resource": "case",
                    "resource_id": second.id,
                },
            ).json()["items"]
            for run in runs:
                response = user.get(f"/activity-log/runs/{run.id}/events")
                assert response.status_code == 200, response.text
                rows = response.json()["items"]
                decisions = [row for row in rows if row["action"] == "duplicate.decided"]
                assert {row["pair_level"] for row in decisions} == {"article", "case"}
                for decision in decisions:
                    assert {rel["run_id"] for rel in decision["relations"]} == {
                        item.id for item in runs
                    }
                    assert decision["case_id"] is None and decision["article_id"] is None
                    assert decision["pending_pair_id"] is None
                report_requeues = [row for row in rows if row["action"] == "case.report_requeued"]
                assert bool(report_requeues) == (run.id == runs[0].id)
                if report_requeues:
                    assert report_requeues[0]["relations"][0]["kind"] == "related_resource"
                    assert report_requeues[0]["current_report_state"] == "pending"
                    approvals = [row for row in rows if row["action"] == "case.clinically_approved"]
                    assert len(approvals) == 1
                    assert approvals[0]["current_report_state"] == "pending"
                assert SECRET not in response.text
            assert user.get("/activity-log/runs/9223372036854775807").status_code == 404
            detail = user.get(f"/activity-log/runs/{runs[0].id}")
            assert detail.status_code == 200, detail.text
            assert detail.json()["closing_counts"] == {"sources": 2, "awaiting_screening": 1}
            sources = {item["source_id"]: item for item in detail.json()["sources_observed"]}
            assert sources[selected_source]["partial_consultations"] == 1
            assert sources[unrecorded_source]["state"] == "unrecorded"
            assert detail.json()["work_observed"] == [
                {"family": family, "active": 1, "ended": 0}
                for family in ("duplicate_obligations", "duplicate_review", "indexing")
            ]
            assert SECRET not in detail.text
            failed = user.get(f"/activity-log/runs/{runs[1].id}")
            assert failed.json()["state"] == "failed"
            assert failed.json()["closure_failure"] == "configuration"
            assert SECRET not in failed.text
            assert user.get(f"/cases/{second.id}").status_code == 404
