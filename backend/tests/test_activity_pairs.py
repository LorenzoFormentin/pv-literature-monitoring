from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from itertools import product

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app import activity_routes, auth
from app.activity_policy import projected_events
from app.audit import Event, record_event
from app.main import app
from app.models import (
    Article,
    CaseDuplicateCandidate,
    DuplicateCandidate,
    DuplicateDecision,
    SearchRun,
)
from tests.test_activity_policy import SECRET
from tests.test_postgres import new_case


def test_pair_projection_matrix(
    activity_engines: tuple[Engine, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEMO_PASSPHRASE", "activity-pair-test")
    monkeypatch.setenv("JWT_SECRET", "synthetic-activity-pair-secret-for-test")
    monkeypatch.setattr(auth, "_audit", lambda *_: None)
    with Session(activity_engines[1]) as db:

        @contextmanager
        def db_session():
            yield db

        monkeypatch.setattr(activity_routes, "get_session", db_session)
        timestamp = datetime.now(UTC)
        runs = [
            SearchRun(
                trigger="scheduled",
                started_at=timestamp + timedelta(days=index),
                finished_at=timestamp + timedelta(days=index, hours=1),
                outcome="succeeded",
            )
            for index in range(2)
        ]
        db.add_all(runs)
        db.flush()
        expected = {}
        blocked_case_ids = []
        for index, scenario in enumerate(("pending", "dismissed", "confirmed", "both_hidden")):
            low, high = new_case(db), new_case(db)
            for item, run in zip((low, high), runs, strict=True):
                db.get_one(Article, item.article_id).search_run_id = run.id
                record_event(
                    db,
                    Event(
                        actor_type="agent",
                        action="case.created",
                        case_id=item.id,
                        article_id=item.article_id,
                        search_run_id=run.id,
                        new_value={"status": "to_be_reviewed"},
                    ),
                )
            article = DuplicateCandidate(
                id=10**9 + index,
                article_low_id=low.article_id,
                article_high_id=high.article_id,
                origin_article_id=low.article_id,
                search_run_id=runs[0].id,
                evidence={"internal": SECRET},
            )
            db.add(article)
            db.flush()
            case = CaseDuplicateCandidate(
                id=article.id,
                case_low_id=low.id,
                case_high_id=high.id,
                origin_case_id=low.id,
                search_run_id=runs[0].id,
            )
            db.add(case)
            db.flush()
            if scenario in ("confirmed", "both_hidden"):
                low.status = "excluded_duplicate"
            if scenario == "both_hidden":
                high.status, high.rejection_reason = "excluded_rejected", SECRET
            if scenario in ("pending", "both_hidden"):
                blocked_case_ids.append(high.id)
            for level in ("article", "case"):
                candidate = {f"{level}_candidate_id": article.id}
                if scenario != "pending":
                    outcome = "confirmed" if scenario == "confirmed" else "dismissed"
                    transition = {}
                    if level == "case" and outcome == "confirmed":
                        transition = dict(
                            excluded_case_id=low.id, retained_case_id=high.id, transition={}
                        )
                    db.add(
                        DuplicateDecision(
                            **candidate,
                            **transition,
                            cycle=1,
                            outcome=outcome,
                            justification=SECRET,
                            actor_role="user",
                            provenance="test",
                            idempotency_key=f"{level}-{scenario}",
                            request_hash="synthetic",
                            review_version="duplicate-review-v2",
                            manifest={},
                            rule_version="synthetic",
                        )
                    )
                if level == "article":
                    action = Event(
                        actor_type="agent",
                        action="article.duplicate_detected",
                        article_id=low.article_id,
                        search_run_id=runs[0].id,
                        new_value={"candidate_id": article.id, "secret": SECRET},
                    )
                else:
                    action = Event(
                        actor_type="agent",
                        action="case.duplicate_detected",
                        case_id=high.id,
                        article_id=high.article_id,
                        search_run_id=runs[1].id,
                        new_value={"candidate_id": article.id, "secret": SECRET},
                    )
                event = record_event(db, action)
                expected[event.id] = (level, scenario, article.id)
        db.flush()
        for role, channel in product(("user", "superadmin"), ("activity", "export")):
            events = projected_events(role, channel)
            rows = db.execute(select(events).where(events.c.id.in_(expected))).all()
            assert len(rows) == len(expected)
            assert SECRET not in repr(rows)
            for row in rows:
                level, scenario, candidate_id = expected[row.id]
                assert row.pair_level == level
                assert row.pending_pair_id == (
                    candidate_id if level == "article" and scenario == "pending" else None
                )
                if level == "case":
                    if scenario in ("pending", "both_hidden"):
                        assert row.case_id is None and row.article_id is None
                    if scenario != "dismissed":
                        assert row._case_low_id is None and row._case_high_id is None
        for role in ("user", "superadmin"):
            with TestClient(app) as client:
                assert client.post(
                    "/auth/login",
                    json={
                        "passphrase": "activity-pair-test",
                        "role": role,
                    },
                ).is_success
                response = client.get(
                    "/activity-log",
                    params={"category": "duplicate", "start": timestamp.isoformat()},
                )
                assert response.status_code == 200
                rows = response.json()["items"]
                assert len(rows) == len(expected)
                assert SECRET not in response.text
                assert sum(row["pending_pair_id"] is not None for row in rows) == 1
                assert all(
                    row["pending_pair_id"] is None for row in rows if row["pair_level"] == "case"
                )
                for case_id in blocked_case_ids:
                    search = {"category": "duplicate", "resource": "case", "resource_id": case_id}
                    assert client.get("/activity-log", params=search).json()["items"] == []
                detail = client.get(
                    f"/activity-log/runs/{runs[0].id}/events",
                    params={
                        "action": "case.duplicate_detected",
                    },
                ).json()["items"]
                assert len(detail) == 1
                assert detail[0]["pair_level"] == "case"
                assert detail[0]["pending_pair_id"] is None
