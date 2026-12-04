"""Original documents: storage/raw/<source>/<year>/<article_id>.(pdf|html), plan 7.4."""

import hashlib
import os
from pathlib import Path
from typing import Literal

from scraper.fetch import FetchError


def save_original(
    root: Path, source: str, year: int, article_id: int, kind: Literal["pdf", "html"], data: bytes
) -> tuple[str, str]:
    """(path relative to the storage root, SHA-256). An original is never overwritten."""
    if kind == "pdf" and not data.startswith(b"%PDF-"):
        raise FetchError(502, "The downloaded file is not a PDF")
    relative = Path("raw", source, str(year), f"{article_id}.{kind}")
    target = root / relative
    digest = hashlib.sha256(data).hexdigest()
    if target.exists():
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise FetchError(409, f"{relative} already exists with different content")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        _write(target, data)
    return relative.as_posix(), digest


def save_markdown(original: Path, markdown: str) -> None:
    """Text of an HTML original, next to it. Derived from it, so it may be written again."""
    _write(original.with_suffix(".md"), markdown.encode("utf-8"))


def _write(target: Path, data: bytes) -> None:
    """All or nothing: an interrupted write never leaves a shorter file that looks complete."""
    partial = target.with_name(target.name + ".part")
    partial.write_bytes(data)
    os.replace(partial, target)
