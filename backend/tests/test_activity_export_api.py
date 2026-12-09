from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import activity_export_access, activity_export_routes, auth
from app.activity_capture import capture
from app.audit import Event, record_event
from app.main import app
from app.models import (
    ActivityExportArtifact,
    ActivityExportSnapshot,
    Case,
    CaseDuplicateCandidate,
    DuplicateDecision,
    SearchRun,
)
from tests.test_postgres import new_case


def test_export_status_revalidates_current_visibility(
    activity_engines: tuple[Engine, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    application = activity_engines[1]
    monkeypatch.setenv("DEMO_PASSPHRASE", "activity-export-api")
    monkeypatch.setenv("JWT_SECRET", "synthetic-activity-export-api-secret")
    monkeypatch.setattr(auth, "_audit", lambda *_: None)
    monkeypatch.setenv("ACTIVITY_EXPORT_MAX_PENDING_PER_ROLE", "100")

    @contextmanager
    def session():
        with Session(application) as db:
            yield db

    monkeypatch.setattr(activity_export_routes, "get_session", session)
    with session() as db:
        at = datetime.now(UTC) - timedelta(days=100)
        run = SearchRun(trigger="scheduled", started_at=at, finished_at=at, outcome="succeeded")
        db.add(run)
        case = new_case(db)
        run_id, case_id = run.id, case.id
        record_event(
            db,
            Event(
                actor_type="agent",
                action="case.created",
                search_run_id=run_id,
                case_id=case_id,
                article_id=case.article_id,
                new_value={"status": "to_be_reviewed"},
            ),
        )
        db.commit()
    scope = {"kind": "run", "run_id": run_id}
    key = uuid4().hex

    def login(client: TestClient, role: str) -> None:
        assert client.post(
            "/auth/login", json={"passphrase": "activity-export-api", "role": role}
        ).is_success

    def post(client: TestClient, request_key: str, **attrs):
        return client.post(
            "/activity-exports",
            headers={"Idempotency-Key": request_key},
            json={"scope": scope, **attrs},
        )

    with TestClient(app) as user, TestClient(app) as admin, TestClient(app) as peer:
        login(user, "user")
        login(peer, "user")
        login(admin, "superadmin")
        barrier = Barrier(2, timeout=5)

        def create(client: TestClient):
            barrier.wait()
            return post(client, key)

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create, client) for client in (user, peer)]
            first, second = [future.result(timeout=10) for future in futures]
        assert first.status_code == second.status_code == 202
        assert first.json() == second.json()
        export_id = first.json()["id"]
        path = f"/activity-exports/{export_id}"
        assert post(user, key, refresh=True).status_code == 409
        assert admin.get(path).status_code == 404
        assert admin.get(f"{path}/versions").status_code == 404
        assert user.get("/activity-exports/9223372036854775807").json() == admin.get(path).json()
        assert post(user, f"{key}-reuse").json()["id"] == export_id
        with session() as db:
            old = capture(db, export_id, max_rows=10, max_bytes=20000, timeout_ms=10000).payload
            db.commit()
        assert old["events"][0]["case_id"] == case_id
        status = user.get(path)
        assert status.status_code == 200 and status.headers["cache-control"] == "private, no-store"
        assert {(row["format"], row["state"]) for row in status.json()["artifacts"]} == {
            ("word", "pending"),
            ("json", "pending"),
        }
        with monkeypatch.context() as policy:
            policy.setattr(activity_export_access, "PROJECTION_VERSION", 100)
            assert user.get(path).status_code == 404
            assert post(user, key).status_code == 409
        with session() as db:
            peer_case = new_case(db)
            pair = CaseDuplicateCandidate(
                case_low_id=case_id,
                case_high_id=peer_case.id,
                origin_case_id=case_id,
                search_run_id=run_id,
            )
            db.add(pair)
            db.flush()
            db.add(
                DuplicateDecision(
                    case_candidate_id=pair.id,
                    cycle=1,
                    outcome="dismissed",
                    justification="Synthetic",
                    actor_role="user",
                    provenance="test",
                    idempotency_key=uuid4().hex,
                    request_hash="synthetic",
                    review_version="duplicate-review-v2",
                    manifest={},
                    rule_version="synthetic",
                )
            )
            recorded = (
                record_event(
                    db,
                    Event(
                        actor_type="user",
                        actor_role="user",
                        action="duplicate.decided",
                        entity_id=f"case:{pair.id}",
                        new_value={"outcome": "dismissed"},
                    ),
                )
                .occurred_at.date()
                .isoformat()
            )
            db.commit()
        interval = user.post(
            "/activity-exports",
            headers={"Idempotency-Key": f"{key}-interval"},
            json={
                "scope": {"kind": "date_range", "first_date": recorded, "last_date": recorded},
                "filters": {"action": "duplicate.decided", "run_id": run_id},
            },
        )
        assert interval.status_code == 202
        interval_id = interval.json()["id"]
        with session() as db:
            indirect = capture(db, interval_id, max_rows=10, max_bytes=20000, timeout_ms=10000)
            [row] = indirect.payload["events"]
            assert row["case_id"] is None
            assert [rel["run_id"] for rel in row["relations"]] == [run_id]
            db.commit()
        assert user.get(f"/activity-exports/{interval_id}").status_code == 200
        with session() as db:
            db.get_one(Case, case_id).status = "excluded_duplicate"
            db.commit()
        assert user.get(path).status_code == 404
        assert user.get(f"/activity-exports/{interval_id}").status_code == 404
        assert user.get(f"{path}/versions").status_code == 404
        assert post(user, f"{key}-blocked").status_code == 409
        new = post(user, f"{key}-refresh", refresh=True)
        assert new.status_code == 202 and new.json()["version"] == 2
        latest = f"/activity-exports/{new.json()['id']}"
        versions = user.get(f"{latest}/versions").json()
        assert [row["version"] for row in versions["items"]] == [2]
        assert user.get(f"{latest}/versions", params={"before_version": 2}).json()["items"] == []
        with session() as db:
            assert db.get_one(ActivityExportSnapshot, export_id).payload == old
            rows = db.scalars(
                select(ActivityExportArtifact).where(
                    ActivityExportArtifact.snapshot_id == export_id,
                )
            ).all()
            assert len(rows) == 2 and rows[0].snapshot_id == rows[1].snapshot_id
            with (
                pytest.raises(IntegrityError, match="ck_activity_artifact_state"),
                db.begin_nested(),
            ):
                rows[0].state = "available"
                db.flush()
            with (
                pytest.raises(IntegrityError, match="fk_activity_artifact_replaces"),
                db.begin_nested(),
            ):
                db.add(
                    ActivityExportArtifact(
                        snapshot_id=export_id,
                        format="word",
                        version=3,
                        renderer_version=1,
                        schema_version=1,
                        replaces_version=2,
                    )
                )
                db.flush()
            rows[0].state = "failed"
            db.flush()
            assert rows[1].state == "pending"
