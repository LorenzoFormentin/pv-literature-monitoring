"""Internal API used by the worker. It does not write to the database: it returns what it
consulted and found, and the worker records it in the audit trail (T14)."""

import os
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, HttpUrl

from scraper import fetch
from scraper.adapters import ADAPTERS, SourceAdapter
from scraper.adapters.base import ArticleMetadata, ParseError, Toc
from scraper.storage import save_original

app = FastAPI(title="Literature Monitoring scraper")


@app.exception_handler(fetch.FetchError)
def fetch_failed(_: Request, error: fetch.FetchError) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=error.status)


class PageRequest(BaseModel):
    adapter: str
    source_url: HttpUrl  # as configured for the source: its host is the only one visited
    url: HttpUrl

    @property
    def host(self) -> str:
        return urlsplit(str(self.source_url)).hostname or ""

    def get_adapter(self) -> SourceAdapter:
        if self.adapter not in ADAPTERS:
            raise HTTPException(422, f"Unknown adapter: {self.adapter}")
        return ADAPTERS[self.adapter]


class TocResponse(Toc):
    consulted_url: str


class DownloadRequest(PageRequest):
    source: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,62}$")]
    year: Annotated[int, Field(ge=1900, le=2100)]
    article_id: Annotated[int, Field(ge=1)]
    kind: Literal["pdf", "html"]


class DownloadResponse(BaseModel):
    consulted_url: str
    path: str
    sha256: str
    size: int
    already_saved: bool = False
    markdown: str | None = None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/adapters")
def adapters() -> list[str]:
    return sorted(ADAPTERS)


@app.post("/toc")
async def toc(body: PageRequest) -> TocResponse:
    adapter = body.get_adapter()
    final, html, _ = await fetch.render(str(body.url), body.host)
    return TocResponse(consulted_url=final, **adapter.parse_toc(html, final).model_dump())


@app.post("/article")
async def article(body: PageRequest) -> ArticleMetadata:
    adapter = body.get_adapter()
    final, html, _ = await fetch.render(str(body.url), body.host)
    try:
        return adapter.parse_article(html, final)
    except ParseError as error:
        raise HTTPException(422, str(error)) from None


@app.post("/download")
async def download(body: DownloadRequest) -> DownloadResponse:
    body.get_adapter()
    url, markdown = str(body.url), None
    if body.kind == "pdf":
        data = await fetch.get_file(url, body.host)
    else:
        url, html, markdown = await fetch.render(url, body.host)
        data = html.encode()
    root = Path(os.environ.get("STORAGE_PATH", "storage"))
    stored = save_original(
        root,
        body.source,
        body.year,
        body.article_id,
        body.kind,
        data,
        str(body.url),  # as asked, not as redirected
        markdown,
    )
    return DownloadResponse(consulted_url=url, **stored._asdict())
