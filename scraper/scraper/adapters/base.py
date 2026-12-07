"""Interface of a source adapter. Adapters only parse HTML: fetching, politeness and storage are
shared (scraper/fetch.py), so an adapter is tested on saved pages without network."""

from abc import ABC, abstractmethod
from datetime import date

from pydantic import BaseModel


class ParseError(ValueError):
    """The page does not have the structure the adapter expects."""


class Toc(BaseModel):
    """Links found on an archive or table-of-contents page."""

    issues: list[str]
    articles: list[str]


class ArticleMetadata(BaseModel):
    url: str
    title: str
    abstract: str | None = None
    authors: list[str] = []
    journal: str | None = None
    issn: str | None = None
    publication_year: int | None = None
    publication_date: date | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None
    doi: str | None = None
    language: str | None = None
    pdf_url: str | None = None


class SourceAdapter(ABC):
    name: str

    @abstractmethod
    def parse_toc(self, html: str, url: str) -> Toc:
        """Issue and article links of the page at url, absolute, in page order, without repeats."""

    @abstractmethod
    def parse_article(self, html: str, url: str) -> ArticleMetadata:
        """Metadata of the article landing page at url. Raise ParseError if it is not one."""
