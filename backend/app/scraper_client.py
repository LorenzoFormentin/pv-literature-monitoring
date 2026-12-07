"""The only door from the backend and the worker to the scraper service."""

from datetime import date
from typing import Annotated, Literal, Protocol

import httpx
from pydantic import BaseModel, StringConstraints, TypeAdapter, ValidationError

from app.config import Settings

TIMEOUT_SECONDS = 5
# A page is loaded in a browser and waits its turn: the scraper does one request at a time per host.
PAGE_TIMEOUT_SECONDS = 300


class ScraperUnavailable(Exception):
    pass


class ScraperError(Exception):
    """A request about one page or document failed. The message is safe to store."""


class SourceRef(BaseModel):
    id: int
    url: str
    adapter: str


class Toc(BaseModel):
    consulted_url: str
    issues: list[str]
    articles: list[str]


class ArticleMetadata(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    abstract: str | None = None
    authors: list[str] = []
    journal: str | None = None
    publication_year: int | None = None
    publication_date: date | None = None
    volume: str | None = None
    pages: str | None = None
    doi: str | None = None
    pdf_url: str | None = None


class Download(BaseModel):
    consulted_url: str
    path: str
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    size: int
    already_saved: bool = False


class Scraper(Protocol):
    def toc(self, source: SourceRef, url: str) -> Toc: ...

    def article(self, source: SourceRef, url: str) -> ArticleMetadata: ...

    def download(
        self,
        source: SourceRef,
        url: str,
        folder: str,
        year: int,
        article_id: int,
        kind: Literal["pdf", "html"],
    ) -> Download: ...


class ScraperClient:
    def __init__(self, base_url: str, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url
        self.transport = transport

    def toc(self, source: SourceRef, url: str) -> Toc:
        return self._post("/toc", source, Toc, url=url)

    def article(self, source: SourceRef, url: str) -> ArticleMetadata:
        return self._post("/article", source, ArticleMetadata, url=url)

    def download(
        self,
        source: SourceRef,
        url: str,
        folder: str,
        year: int,
        article_id: int,
        kind: Literal["pdf", "html"],
    ) -> Download:
        return self._post(
            "/download",
            source,
            Download,
            url=url,
            source=folder,
            year=year,
            article_id=article_id,
            kind=kind,
        )

    def _post[T: BaseModel](self, path: str, ref: SourceRef, answer: type[T], **body: object) -> T:
        body = {"adapter": ref.adapter, "source_url": ref.url} | body
        try:
            with httpx.Client(
                base_url=self.base_url, timeout=PAGE_TIMEOUT_SECONDS, transport=self.transport
            ) as http:
                response = http.post(path, json=body)
            if response.status_code != 200:
                raise ScraperError(f"{response.status_code} {_detail(response)}".strip())
            return answer.model_validate_json(response.content)
        except httpx.HTTPError as error:
            raise ScraperError(f"The scraper did not answer ({type(error).__name__})") from error
        except ValidationError as error:
            raise ScraperError("Unexpected answer from the scraper") from error


def _detail(response: httpx.Response) -> str:
    try:
        detail = response.json()["detail"]
    except (ValueError, KeyError, TypeError):
        return ""
    return detail[:300] if isinstance(detail, str) else ""


def list_adapters() -> list[str]:
    try:
        response = httpx.get(f"{Settings().scraper_url}/adapters", timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        return TypeAdapter(list[str]).validate_python(response.json())
    except (httpx.HTTPError, ValueError, ValidationError) as error:
        raise ScraperUnavailable from error
