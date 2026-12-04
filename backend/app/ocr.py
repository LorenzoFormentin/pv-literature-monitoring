"""Text extraction behind OcrClient, so the plan B engine (PyMuPDF + Tesseract, ADR 0002) can
replace Docling. Every block keeps where it comes from: page and position."""

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Protocol

import httpx
from pydantic import BaseModel

# Docling's memory grows with the pages of one conversion, so a PDF is sent in small ranges.
CHUNK_PAGES = 5
# Per range: the first conversion loads the models and scans are slow (ADR 0002, 0008).
DEADLINE_SECONDS = 600


class OcrError(Exception):
    pass


class Page(BaseModel):
    number: int
    width: float
    height: float


class Location(BaseModel):
    """A box on a page, in PDF points from the top-left corner."""

    page: int
    left: float
    top: float
    right: float
    bottom: float


class Block(BaseModel):
    index: int  # reading order; for HTML this is the position, as there are no pages
    label: str
    text: str
    locations: list[Location] = []  # more than one when a block continues on another page


class ExtractedText(BaseModel):
    engine: str
    pages: list[Page] = []
    blocks: list[Block]


class OcrClient(Protocol):
    def extract(self, pdf: Path) -> ExtractedText: ...


class DoclingClient:
    """docling-serve, asynchronous API: a long scan outlasts the synchronous one."""

    def __init__(self, base_url: str, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url
        self.transport = transport

    def extract(self, pdf: Path) -> ExtractedText:
        pages: list[Page] = []
        blocks: list[Block] = []
        try:
            with httpx.Client(base_url=self.base_url, timeout=60, transport=self.transport) as http:
                first = 1
                while True:
                    result = self._convert(http, pdf, first, first + CHUNK_PAGES - 1)
                    if first > 1 and _past_the_end(result):
                        break  # the page count is a multiple of the range
                    if result["status"] != "success":
                        # A partially read article could hide a case: treat it as a failure.
                        raise OcrError(f"OCR conversion ended as {result['status']}")
                    part = parse_docling(result["document"]["json_content"])
                    pages += part.pages
                    blocks += [
                        block.model_copy(update={"index": len(blocks) + block.index})
                        for block in part.blocks
                    ]
                    if len(part.pages) < CHUNK_PAGES:
                        break
                    first += CHUNK_PAGES
        except httpx.HTTPError as error:
            raise OcrError(f"OCR service unreachable: {type(error).__name__}") from error
        except (KeyError, TypeError, IndexError, ValueError) as error:
            raise OcrError(f"Unexpected OCR response: {type(error).__name__}") from error
        return ExtractedText(engine="docling", pages=pages, blocks=blocks)

    def _convert(self, http: httpx.Client, pdf: Path, first: int, last: int) -> dict[str, Any]:
        deadline = time.monotonic() + DEADLINE_SECONDS
        with pdf.open("rb") as file:
            task = _json(
                http.post(
                    "/v1/convert/file/async",
                    files={"files": (pdf.name, file, "application/pdf")},
                    data={
                        "to_formats": "json",
                        "do_ocr": "true",
                        "include_images": "false",  # only text is used
                        "page_range": [str(first), str(last)],
                    },
                )
            )["task_id"]
        status = "pending"
        while status in ("pending", "started"):
            if time.monotonic() > deadline:
                raise OcrError("OCR did not finish in time")
            status = _json(http.get(f"/v1/status/poll/{task}", params={"wait": 5}))["task_status"]
            if status in ("pending", "started"):
                time.sleep(1)
        if status != "success":
            raise OcrError(f"OCR task ended as {status}")
        return _json(http.get(f"/v1/result/{task}"))


def _past_the_end(result: dict[str, Any]) -> bool:
    """How docling-serve 1.41.0 answers a range that starts after the last page."""
    return result["status"] == "failure" and any(
        "fewer than the requested page_range start" in error.get("error_message", "")
        for error in result.get("errors", [])
    )


def _json(response: httpx.Response) -> Any:
    response.raise_for_status()
    return response.json()


def parse_docling(document: dict[str, Any]) -> ExtractedText:
    """DoclingDocument to blocks, following the reading order of its body tree. Running headers
    and footers (the "furniture" layer) are left out."""
    pages = {
        int(number): Page(number=int(number), **page["size"])
        for number, page in document["pages"].items()
    }

    def walk(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
        for child in node.get("children", []):
            _, kind, position = child["$ref"].split("/")
            item = document[kind][int(position)]
            if item.get("content_layer", "body") == "body":
                yield item
                yield from walk(item)

    def location(prov: dict[str, Any]) -> Location:
        box, page = prov["bbox"], prov["page_no"]
        top, bottom = box["t"], box["b"]
        if box["coord_origin"] == "BOTTOMLEFT":
            top, bottom = pages[page].height - top, pages[page].height - bottom
        return Location(page=page, left=box["l"], top=top, right=box["r"], bottom=bottom)

    blocks: list[Block] = []
    for item in walk(document["body"]):
        if grid := item.get("data", {}).get("grid"):  # table: one line per row
            text = "\n".join(" | ".join(cell["text"] for cell in row) for row in grid)
        else:
            text = item.get("text", "")
        if text.strip():
            blocks.append(
                Block(
                    index=len(blocks),
                    label=item.get("label", "text"),
                    text=text,
                    locations=[location(prov) for prov in item.get("prov", [])],
                )
            )
    return ExtractedText(engine="docling", pages=list(pages.values()), blocks=blocks)


def parse_markdown(markdown: str) -> ExtractedText:
    """HTML articles: the scraper's Markdown, one block per paragraph."""
    paragraphs = [part.strip() for part in markdown.replace("\r\n", "\n").split("\n\n")]
    blocks = [
        Block(index=index, label="paragraph", text=text)
        for index, text in enumerate(filter(None, paragraphs))
    ]
    return ExtractedText(engine="scraper-markdown", blocks=blocks)
