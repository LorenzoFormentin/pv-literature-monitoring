"""Original documents: storage/raw/<source>/<year>/<article_id>.(pdf|html), plan 7.4."""

import hashlib
import os
from pathlib import Path
from typing import Literal, NamedTuple

from scraper.fetch import FetchError


class Stored(NamedTuple):
    path: str  # relative to the storage root
    sha256: str
    size: int
    already_saved: bool  # the original on disk is older than this download and was kept
    markdown: str | None


def save_original(
    root: Path,
    source: str,
    year: int,
    article_id: int,
    kind: Literal["pdf", "html"],
    data: bytes,
    url: str,
    markdown: str | None = None,
) -> Stored:
    """Store a download. An original is never overwritten.

    Next to it, <id>.<kind>.url records where it came from. A later download from the same URL
    keeps the stored original, whatever changed on the page (ADR 0007); a different content from
    another URL is a conflict, so one article can never take the document of another.
    """
    if kind == "pdf" and not data.startswith(b"%PDF-"):
        raise FetchError(502, "The downloaded file is not a PDF")
    relative = Path("raw", source, str(year), f"{article_id}.{kind}")
    target = root / relative
    origin = target.with_name(target.name + ".url")
    if target.exists():
        stored = target.read_bytes()
        same_url = origin.is_file() and origin.read_text(encoding="utf-8") == url
        if stored != data and not same_url:
            raise FetchError(409, f"{relative.as_posix()} already exists with different content")
        text = target.with_suffix(".md")
        return Stored(
            relative.as_posix(),
            hashlib.sha256(stored).hexdigest(),
            len(stored),
            True,
            text.read_text(encoding="utf-8") if kind == "html" and text.is_file() else None,
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    # The original is written last: if it exists, its origin and its text exist too.
    _write(origin, url.encode("utf-8"))
    if markdown is not None:
        save_markdown(target, markdown)
    _write(target, data)
    digest = hashlib.sha256(data).hexdigest()
    return Stored(relative.as_posix(), digest, len(data), False, markdown)


def save_markdown(original: Path, markdown: str) -> None:
    """Text of an HTML original, next to it."""
    _write(original.with_suffix(".md"), markdown.encode("utf-8"))


def _write(target: Path, data: bytes) -> None:
    """All or nothing: an interrupted write never leaves a shorter file that looks complete."""
    partial = target.with_name(target.name + ".part")
    partial.write_bytes(data)
    os.replace(partial, target)
