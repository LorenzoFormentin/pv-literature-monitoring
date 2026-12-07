"""Extraction job against PostgreSQL and a temporary storage folder. Everything is rolled back."""

import hashlib
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.extraction import extract_article
from app.models import Article, AuditEvent, SearchRun, Source
from app.ocr import Block, ExtractedText, OcrError

PDF = b"%PDF-1.7 synthetic"


class FakeOcr:
    def __init__(self, error: str | None = None) -> None:
        self.error = error

    def extract(self, pdf: Path) -> ExtractedText:
        if self.error:
            raise OcrError(self.error)
        return ExtractedText(engine="fake", blocks=[Block(index=0, label="text", text="Ciò è")])


@pytest.fixture
def db(engines: tuple[Engine, Engine]) -> Iterator[Session]:
    with engines[1].connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


def new_article(db: Session, root: Path, name: str, data: bytes, **fields: object) -> int:
    path = root / "raw" / "s" / "2026" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    source = Source(name=f"test {uuid4()}")
    db.add(source)
    db.flush()
    values = {
        "storage_path": f"raw/s/2026/{name}",
        "sha256": hashlib.sha256(data).hexdigest(),
    } | fields
    article = Article(
        source_id=source.id, title="t", discovered_at=datetime.now(UTC), status="fetched", **values
    )
    db.add(article)
    db.commit()
    return article.id


def last_event(db: Session, article_id: int) -> AuditEvent:
    return db.scalars(
        select(AuditEvent).where(AuditEvent.article_id == article_id).order_by(AuditEvent.id.desc())
    ).first()


@pytest.mark.parametrize("legacy_uppercase", [False, True])
def test_pdf_text_is_stored_and_recorded(
    db: Session, tmp_path: Path, legacy_uppercase: bool
) -> None:
    run = SearchRun(trigger="manual", finished_at=datetime.now(UTC))
    db.add(run)
    db.flush()
    digest = hashlib.sha256(PDF).hexdigest()
    article_id = new_article(
        db, tmp_path, "1.pdf", PDF, sha256=digest.upper() if legacy_uppercase else digest
    )

    path = extract_article(db, article_id, tmp_path, FakeOcr(), search_run_id=run.id)

    stored = (tmp_path / path).read_bytes()
    assert path == f"extracted/{article_id}.json"
    assert json.loads(stored)["blocks"][0]["text"] == "Ciò è"
    article = db.get_one(Article, article_id)
    assert article.status == "text_extracted"
    assert article.sha256 == digest
    event = last_event(db, article_id)
    assert (event.action, event.actor_type, event.search_run_id) == (
        "article.text_extracted",
        "agent",
        run.id,
    )
    assert event.agent_details["input_hash"] == hashlib.sha256(PDF).hexdigest()
    assert event.agent_details["output_hash"] == hashlib.sha256(stored).hexdigest()


def test_html_uses_the_markdown_of_the_scraper(db: Session, tmp_path: Path) -> None:
    article_id = new_article(db, tmp_path, "2.html", b"<p>x</p>")
    markdown = b"One.\n\nTwo."
    (tmp_path / "raw/s/2026/2.md").write_bytes(markdown)
    path = extract_article(db, article_id, tmp_path, FakeOcr("must not be called"))
    assert len(json.loads((tmp_path / path).read_text())["blocks"]) == 2
    event = last_event(db, article_id)
    assert event.actor_type == "system"
    assert event.agent_details["input_hash"] == hashlib.sha256(markdown).hexdigest()


def test_time_limit_is_recorded(db: Session, tmp_path: Path) -> None:
    class SlowOcr:
        def extract(self, pdf: Path) -> ExtractedText:
            raise SoftTimeLimitExceeded()

    article_id = new_article(db, tmp_path, "8.pdf", PDF)
    with pytest.raises(SoftTimeLimitExceeded):
        extract_article(db, article_id, tmp_path, SlowOcr())
    assert db.get(Article, article_id).status == "text_extraction_failed"
    assert last_event(db, article_id).reason == "SoftTimeLimitExceeded"


@pytest.mark.parametrize(
    ("name", "fields", "engine", "reason"),
    [
        ("3.pdf", {}, FakeOcr("OCR task ended as failure"), "OCR task ended as failure"),
        ("4.pdf", {"sha256": "0" * 64}, FakeOcr(), "does not match"),
        ("5.pdf", {"storage_path": "raw/../../etc/passwd"}, FakeOcr(), "missing"),
        ("6.pdf", {"storage_path": None}, FakeOcr(), "no stored original"),
        ("7.html", {}, FakeOcr(), "Markdown"),
    ],
)
def test_failures_are_recorded(
    db: Session, tmp_path: Path, name: str, fields: dict, engine: FakeOcr, reason: str
) -> None:
    article_id = new_article(db, tmp_path, name, PDF, **fields)
    with pytest.raises(OcrError, match=reason):
        extract_article(db, article_id, tmp_path, engine)
    assert db.get(Article, article_id).status == "text_extraction_failed"
    event = last_event(db, article_id)
    assert event.action == "article.text_extraction_failed" and reason in event.reason
    assert not (tmp_path / "extracted" / f"{article_id}.json").exists()
