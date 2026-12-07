"""Text of one article: storage/raw original -> storage/extracted/<article_id>.json (plan 7.4)."""

import hashlib
import os
import time
from pathlib import Path

from sqlalchemy.orm import Session

from app.audit import AgentDetails, Event, record_event
from app.indexing_jobs import enqueue_indexing
from app.models import Article
from app.ocr import ExtractedText, OcrClient, OcrError, parse_markdown


class ExtractedArticle(ExtractedText):
    article_id: int


def _read_original(article: Article, root: Path) -> tuple[Path, str]:
    """(path, SHA-256) of the stored original, checked against what was recorded at download."""
    if not article.storage_path:
        raise OcrError("The article has no stored original")
    path = (root / article.storage_path).resolve()
    if not path.is_relative_to((root / "raw").resolve()) or not path.is_file():
        raise OcrError("The stored original is missing")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if article.sha256 and article.sha256.lower() != digest:
        raise OcrError("The stored original does not match its recorded hash")
    return path, digest


def _extract(article: Article, root: Path, ocr: OcrClient) -> tuple[ExtractedText, str, str]:
    """(text, SHA-256 of the file the text was read from)."""
    path, original_digest = _read_original(article, root)
    digest = original_digest
    if path.suffix == ".pdf":
        text = ocr.extract(path)
    elif path.suffix == ".html":
        markdown = path.with_suffix(".md")  # written by the scraper next to the original
        if not markdown.is_file():
            raise OcrError("The Markdown of the HTML original is missing")
        data = markdown.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        text = parse_markdown(data.decode("utf-8"))
    else:
        raise OcrError(f"Unsupported original: {path.suffix}")
    if not text.blocks:
        raise OcrError("No text found in the original")
    return text, digest, original_digest


def extract_article(
    db: Session, article_id: int, root: Path, ocr: OcrClient, search_run_id: int | None = None
) -> str:
    """Extract, store and record. Commits. Returns the path relative to the storage root.

    No transaction stays open while the OCR works. A failure is recorded and raised again.
    """
    article = db.get(Article, article_id)
    if article is None:
        raise ValueError(f"Article {article_id} does not exist")
    db.expunge(article)
    db.commit()

    actor = "agent" if search_run_id else "system"
    started = time.monotonic()

    def record(
        action: str, status: str, original_digest: str | None = None, **fields: object
    ) -> None:
        stored = db.get_one(Article, article_id)
        stored.status = status
        if original_digest is not None:
            stored.sha256 = original_digest
        record_event(
            db,
            Event(
                actor_type=actor,
                action=action,
                article_id=article_id,
                search_run_id=search_run_id,
                **fields,
            ),
        )
        if status == "text_extracted":
            enqueue_indexing(db, article_id=article_id, search_run_id=search_run_id)
        db.commit()

    def duration() -> int:
        return int((time.monotonic() - started) * 1000)

    try:
        text, input_hash, original_digest = _extract(article, root, ocr)
        data = ExtractedArticle(article_id=article_id, **text.model_dump()).model_dump_json()
        relative = Path("extracted", f"{article_id}.json")
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".part")
        # shortcut: a new extraction replaces the previous one. Cases keep the text of their
        # passages (ADR 0015), so they stay readable; keep versions if the block numbers must too.
        partial.write_text(data, encoding="utf-8")
        os.replace(partial, target)
    except Exception as error:  # whatever stopped it, a time limit included, is recorded
        reason = str(error) if isinstance(error, OcrError) else type(error).__name__
        record(
            "article.text_extraction_failed",
            "text_extraction_failed",
            reason=reason,
            agent_details=AgentDetails(duration_ms=duration(), outcome="failed"),
        )
        raise
    record(
        "article.text_extracted",
        "text_extracted",
        original_digest=original_digest,
        new_value={
            "path": relative.as_posix(),
            "engine": text.engine,
            "pages": len(text.pages),
            "blocks": len(text.blocks),
        },
        agent_details=AgentDetails(
            input_hash=input_hash,
            output_hash=hashlib.sha256(data.encode()).hexdigest(),
            duration_ms=duration(),
            outcome="succeeded",
        ),
    )
    return relative.as_posix()
