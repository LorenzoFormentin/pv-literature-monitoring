"""What the search needs from outside, so tests can replace each part."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from agent.providers import LLMProvider
from app.ocr import OcrClient
from app.scraper_client import Scraper


@dataclass(frozen=True)
class Deps:
    session: Callable[[], AbstractContextManager[Session]]
    scraper: Scraper
    ocr: OcrClient
    storage_path: Path
    llm: LLMProvider
    screening_enabled: bool = False
