"""Docling client and parsers, with a simulated service."""

from pathlib import Path
from typing import Any

import httpx
import pytest

from app import ocr
from app.ocr import DoclingClient, OcrError, parse_docling, parse_markdown


def prov(page: int, top: float, bottom: float) -> dict[str, Any]:
    box = {"l": 10, "t": top, "r": 90, "b": bottom, "coord_origin": "BOTTOMLEFT"}
    return {"page_no": page, "bbox": box}


def ref(path: str) -> dict[str, str]:
    return {"$ref": f"#/{path}"}


# Reduced from the shape returned by docling-serve 1.41.0; the content is synthetic.
DOCUMENT: dict[str, Any] = {
    "pages": {
        "1": {"size": {"width": 100, "height": 200}},
        "2": {"size": {"width": 100, "height": 200}},
    },
    "body": {"children": [ref("texts/0"), ref("groups/0"), ref("tables/0"), ref("pictures/0")]},
    "groups": [{"label": "list", "children": [ref("texts/2")]}],
    "texts": [
        {"label": "page_header", "content_layer": "furniture", "text": "Journal 2026", "prov": []},
        {"label": "caption", "text": "Figure 1", "prov": [prov(2, 50, 40)]},
        {
            "label": "list_item",
            "text": "first item",
            "prov": [prov(1, 150, 130), prov(2, 190, 180)],
        },
    ],
    "tables": [
        {
            "label": "table",
            "prov": [prov(2, 100, 60)],
            "data": {"grid": [[{"text": "a"}, {"text": "b"}]]},
        }
    ],
    "pictures": [{"label": "picture", "prov": [], "children": [ref("texts/1")]}],
}


def test_blocks_follow_reading_order_and_keep_their_position() -> None:
    text = parse_docling(DOCUMENT)
    assert [(b.index, b.label, b.text) for b in text.blocks] == [
        (0, "list_item", "first item"),
        (1, "table", "a | b"),
        (2, "caption", "Figure 1"),
    ]
    first, second = text.blocks[0].locations
    assert (first.page, first.top, first.bottom) == (1, 50, 70)  # from the top-left corner
    assert second.page == 2
    assert len(text.pages) == 2


def test_markdown_paragraphs() -> None:
    text = parse_markdown("# Title\r\n\r\nFirst paragraph,\nsame one.\n\n\n\nSecond.\n")
    assert [b.text for b in text.blocks] == ["# Title", "First paragraph,\nsame one.", "Second."]
    assert text.pages == [] and text.blocks[2].index == 2


def service(status: str = "success", result: str = "success") -> httpx.MockTransport:
    polls = iter(["started", status])

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/convert/file/async":
            return httpx.Response(200, json={"task_id": "t"})
        if request.url.path == "/v1/status/poll/t":
            return httpx.Response(200, json={"task_status": next(polls)})
        body = {"status": result, "document": {"json_content": DOCUMENT}}
        return httpx.Response(200, json=body)

    return httpx.MockTransport(handle)


@pytest.fixture
def pdf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(ocr.time, "sleep", lambda _: None)
    path = tmp_path / "a.pdf"
    path.write_bytes(b"%PDF-1.7")
    return path


def test_client_submits_waits_and_parses(pdf: Path) -> None:
    assert len(DoclingClient("http://ocr", service()).extract(pdf).blocks) == 3


@pytest.mark.parametrize(
    ("transport", "message"),
    [
        (service(status="failure"), "task ended as failure"),
        (service(result="partial_success"), "partial_success"),
        (httpx.MockTransport(lambda _: httpx.Response(500)), "unreachable"),
        (httpx.MockTransport(lambda _: httpx.Response(200, json={})), "Unexpected"),
    ],
)
def test_client_failures(pdf: Path, transport: httpx.MockTransport, message: str) -> None:
    with pytest.raises(OcrError, match=message):
        DoclingClient("http://ocr", transport).extract(pdf)
