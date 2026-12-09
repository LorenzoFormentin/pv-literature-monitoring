"""Opt-in real Mailpit acceptance and process-loss regression."""

import json
import os
import subprocess
import sys
from datetime import timedelta
from email import policy
from email.parser import BytesParser
from time import monotonic
from urllib.request import ProxyHandler, build_opener
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import support_smtp
from app.config import Settings
from app.models import SupportTicket
from app.support_routes import SupportRequest, submit
from app.support_work import claim

pytestmark = pytest.mark.skipif(
    os.getenv("TEST_SUPPORT_MAILPIT") != "1", reason="Requires isolated real Mailpit"
)


@pytest.mark.parametrize("send_before_exit", [False, True])
def test_process_exit_and_reconciliation(support_engines, send_before_exit):
    _, engine = support_engines
    settings = Settings(
        db_host=engine.url.host,
        db_port=engine.url.port,
        db_name=engine.url.database,
        db_user=engine.url.username,
        db_password=engine.url.password,
        support_enabled=True,
        support_smtp_host="mailpit",
        support_smtp_sender=support_smtp.SENDER,
        support_smtp_recipient=support_smtp.RECIPIENT,
    )
    with Session(engine) as db:
        receipt = submit(
            db,
            settings,
            "user",
            uuid4(),
            SupportRequest(
                subject="Synthetic crash boundary",
                page="Other",
                description="Synthetic Mailpit capture",
            ),
        )
        message_id = db.get(SupportTicket, receipt.ticket_id).message_id
    target = str(receipt.ticket_id)
    env = {
        **os.environ,
        "DB_HOST": settings.db_host,
        "DB_PORT": str(settings.db_port),
        "DB_NAME": settings.db_name,
        "DB_USER": settings.db_user,
        "DB_PASSWORD": settings.db_password.get_secret_value(),
        "SUPPORT_ENABLED": "true",
        "SUPPORT_SMTP_HOST": "mailpit",
        "SUPPORT_SMTP_SENDER": support_smtp.SENDER,
        "SUPPORT_SMTP_RECIPIENT": support_smtp.RECIPIENT,
    }
    script = """
import os
import sys
from app.db import get_session
from app.support_smtp import Outcome, send_bounded
from app.support_work import claim
with get_session() as db:
    work = claim(db)
    assert str(work[0]) == sys.argv[1]
    db.commit()
if sys.argv[2] == "True":
    assert send_bounded(work[2]) is Outcome.ACCEPTED
os._exit(27)
"""
    started = monotonic()
    process = subprocess.run(
        [sys.executable, "-c", script, target, str(send_before_exit)],
        env=env,
        timeout=15,
        capture_output=True,
    )
    assert process.returncode == 27
    assert monotonic() - started < 15

    def recovery(*args):
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "app.recover_support_ticket",
                target,
                "--worker-stopped",
                *args,
            ],
            env=env,
            timeout=15,
            capture_output=True,
        ).returncode

    assert recovery("--resend-accept-duplicate-risk") == 2
    with Session(engine) as db:
        row = db.get(SupportTicket, receipt.ticket_id)
        assert row.state == "sending"
        now = db.scalar(select(func.clock_timestamp()))
        row.lease_until = now - timedelta(seconds=1)
        db.commit()
    with Session(engine) as db:
        assert claim(db) is None
        db.commit()
        assert db.get(SupportTicket, receipt.ticket_id).state == "uncertain"

    opener = build_opener(ProxyHandler({}))
    with opener.open(f"http://{support_smtp.MAILPIT_IP}:8025/api/v1/messages", timeout=3) as reply:
        captures = json.load(reply)["messages"]
    matching = [
        item for item in captures if item["MessageID"].strip("<>") == message_id.strip("<>")
    ]
    assert len(matching) == int(send_before_exit)
    if matching:
        capture = matching[0]
        assert capture["From"]["Address"] == support_smtp.SENDER
        assert [person["Address"] for person in capture["To"]] == [support_smtp.RECIPIENT]

        with opener.open(
            f"http://{support_smtp.MAILPIT_IP}:8025/api/v1/message/{capture['ID']}/raw",
            timeout=3,
        ) as reply:
            message = BytesParser(policy=policy.default).parsebytes(reply.read())
        assert message["Message-ID"] == message_id
        assert "Synthetic Mailpit capture" in message.get_body().get_content()

        assert recovery("--capture", "nonexistent-synthetic-id") == 2
        assert recovery("--capture", capture["ID"]) == 0
        assert recovery("--resend-accept-duplicate-risk") == 2
        with Session(engine) as db:
            row = db.get(SupportTicket, receipt.ticket_id)
            assert row.state == "smtp_accepted"
            assert row.message_id == message_id
    else:
        assert recovery("--resend-accept-duplicate-risk") == 0
        with Session(engine) as db:
            row = db.get(SupportTicket, receipt.ticket_id)
            assert (row.state, row.attempts) == ("pending", 0)
            assert row.message_id == message_id
