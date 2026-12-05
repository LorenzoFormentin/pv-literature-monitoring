import json

import httpx
import pytest

from app.scraper_client import ScraperClient, ScraperError, SourceRef

SOURCE = SourceRef(id=3, url="https://journal.invalid/archive", adapter="ojs")


def client(handler) -> ScraperClient:
    return ScraperClient("http://scraper.invalid", httpx.MockTransport(handler))


def test_download_sends_the_source_and_reads_the_answer() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/download"
        body = json.loads(request.content)
        assert (body["adapter"], body["source_url"], body["source"]) == (
            "ojs",
            SOURCE.url,
            "source-3",
        )
        return httpx.Response(
            200,
            json={
                "consulted_url": body["url"],
                "path": "raw/source-3/2026/7.pdf",
                "sha256": "a" * 64,
                "size": 1,
                "markdown": None,
            },
        )

    answer = client(handler).download(
        SOURCE, "https://journal.invalid/7.pdf", "source-3", 2026, 7, "pdf"
    )
    assert answer.path == "raw/source-3/2026/7.pdf"


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(422, json={"detail": "Not an article page"}), "422 Not an article page"),
        (httpx.Response(500, text="<html>"), "500"),
        (httpx.Response(200, json={"title": " "}), "Unexpected answer"),
    ],
)
def test_a_bad_answer_is_one_error(response: httpx.Response, message: str) -> None:
    with pytest.raises(ScraperError, match=message):
        client(lambda _: response).article(SOURCE, "https://journal.invalid/1")


def test_an_unreachable_scraper_is_the_same_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no", request=request)

    with pytest.raises(ScraperError, match="did not answer"):
        client(handler).toc(SOURCE, SOURCE.url)
