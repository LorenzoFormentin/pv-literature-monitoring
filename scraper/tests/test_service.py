"""Service, URL rules and storage, without network: DNS, HTTP and the browser are replaced."""

import asyncio
import socket
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from scraper import fetch
from scraper.main import app
from scraper.storage import save_markdown, save_original

HOST = "journal.example.org"
SOURCE = f"https://{HOST}/index.php/j"
PDF = b"%PDF-1.7 synthetic"


@pytest.fixture(autouse=True)
def dns(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    addresses = {HOST: "93.184.216.34"}

    def resolve(host: str, *_: object) -> list:
        if host not in addresses:
            raise socket.gaierror
        return [(None, None, None, "", (addresses[host], 0))]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    return addresses


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> dict[str, httpx.Response]:
    """A fake website: path -> response."""
    pages = {"/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /private/\n")}

    def handle(request: httpx.Request) -> httpx.Response:
        return pages.get(request.url.path, httpx.Response(404))

    monkeypatch.setattr(
        fetch, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handle))
    )
    monkeypatch.setattr(fetch, "politeness", fetch.Politeness())
    monkeypatch.setattr(fetch, "MIN_DELAY_SECONDS", 0)
    return pages


def get(path: str) -> bytes:
    return asyncio.run(fetch.get_file(f"https://{HOST}{path}", HOST))


@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "https://other.example.com/a", f"https://user@{HOST}/a"],
)
def test_url_outside_the_source_is_refused(url: str) -> None:
    with pytest.raises(fetch.FetchError):
        fetch.check_url(url, HOST)


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "::1"])
def test_internal_addresses_are_refused(dns: dict[str, str], address: str) -> None:
    dns[HOST] = address
    with pytest.raises(fetch.FetchError, match="not a public address"):
        fetch.check_url(SOURCE, HOST)


def test_robots_and_redirects_are_respected(site: dict[str, httpx.Response]) -> None:
    site["/file.pdf"] = httpx.Response(200, content=PDF)
    site["/moved"] = httpx.Response(302, headers={"location": "/file.pdf"})
    site["/away"] = httpx.Response(302, headers={"location": "http://169.254.169.254/"})
    assert get("/moved") == PDF
    for path, status in (("/private/a.pdf", 403), ("/away", 422), ("/missing", 502)):
        with pytest.raises(fetch.FetchError) as error:
            get(path)
        assert error.value.status == status


def test_size_limit(site: dict[str, httpx.Response], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch, "MAX_BYTES", 4)
    monkeypatch.setattr(fetch.Politeness, "wait", lambda *_: asyncio.sleep(0))
    site["/big"] = httpx.Response(200, content=PDF)
    with pytest.raises(fetch.FetchError) as error:
        get("/big")
    assert error.value.status == 413


def test_original_is_stored_once_and_never_overwritten(tmp_path: Path) -> None:
    url = f"{SOURCE}/article/download/7/1"
    first = save_original(tmp_path, "s", 2026, 7, "pdf", PDF, url)
    assert first.path == "raw/s/2026/7.pdf" and not first.already_saved
    assert (tmp_path / first.path).read_bytes() == PDF
    # Same URL, changed bytes: the stored original is kept and reported.
    again = save_original(tmp_path, "s", 2026, 7, "pdf", PDF + b"x", url)
    assert again == first._replace(already_saved=True)
    assert (tmp_path / first.path).read_bytes() == PDF
    # Another URL under the same id is another document.
    with pytest.raises(fetch.FetchError, match="different content") as error:
        save_original(tmp_path, "s", 2026, 7, "pdf", PDF + b"x", url + "0")
    assert error.value.status == 409
    with pytest.raises(fetch.FetchError, match="not a PDF"):
        save_original(tmp_path, "s", 2026, 8, "pdf", b"<html>", url)


def test_an_html_page_saved_again_keeps_its_first_text(tmp_path: Path) -> None:
    url = f"{SOURCE}/article/view/1"
    first = save_original(tmp_path, "s", 2026, 9, "html", b"<p>a</p>", url, "a")
    again = save_original(tmp_path, "s", 2026, 9, "html", b"<p>b</p>", url, "b")
    assert (again.markdown, again.sha256) == ("a", first.sha256)
    assert (tmp_path / "raw/s/2026/9.md").read_text(encoding="utf-8") == "a"


def test_a_file_of_unknown_origin_is_not_taken_over(tmp_path: Path) -> None:
    (tmp_path / "raw/s/2026").mkdir(parents=True)
    (tmp_path / "raw/s/2026/7.pdf").write_bytes(PDF)
    with pytest.raises(fetch.FetchError, match="different content"):
        save_original(tmp_path, "s", 2026, 7, "pdf", PDF + b"x", f"{SOURCE}/x")


def test_interrupted_markdown_write_keeps_the_previous_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = tmp_path / "1.html"
    save_markdown(original, "complete")

    def interrupted(*_: object) -> None:
        raise OSError

    monkeypatch.setattr("os.replace", interrupted)
    with pytest.raises(OSError):
        save_markdown(original, "half")
    assert (tmp_path / "1.md").read_text(encoding="utf-8") == "complete"


def test_download_endpoint(
    site: dict[str, httpx.Response], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORAGE_PATH", str(tmp_path))
    site["/f.pdf"] = httpx.Response(200, content=PDF)
    body = {
        "adapter": "ojs",
        "source_url": SOURCE,
        "url": f"https://{HOST}/f.pdf",
        "source": "example",
        "year": 2026,
        "article_id": 1,
        "kind": "pdf",
    }
    client = TestClient(app)
    response = client.post("/download", json=body)
    assert response.status_code == 200 and response.json()["path"] == "raw/example/2026/1.pdf"
    assert client.post("/download", json=body | {"source": "../x"}).status_code == 422
    assert client.post("/download", json=body | {"adapter": "none"}).status_code == 422
    assert client.post("/download", json=body | {"url": "http://localhost/"}).status_code == 422


def test_toc_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    async def render(url: str, host: str) -> tuple[str, str, str]:
        return url, '<a href="/index.php/j/article/view/1">a</a>', ""

    monkeypatch.setattr(fetch, "render", render)
    body = {"adapter": "ojs", "source_url": SOURCE, "url": f"{SOURCE}/issue/current"}
    response = TestClient(app).post("/toc", json=body)
    assert response.json()["articles"] == [f"{SOURCE}/article/view/1"]
    assert response.json()["consulted_url"] == body["url"]


def test_html_download_keeps_the_markdown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def render(url: str, host: str) -> tuple[str, str, str]:
        return url, "<p>Testo</p>", "Testo"

    monkeypatch.setattr(fetch, "render", render)
    monkeypatch.setenv("STORAGE_PATH", str(tmp_path))
    body = {
        "adapter": "ojs",
        "source_url": SOURCE,
        "url": f"{SOURCE}/article/view/1",
        "source": "example",
        "year": 2026,
        "article_id": 2,
        "kind": "html",
    }
    assert TestClient(app).post("/download", json=body).status_code == 200
    assert (tmp_path / "raw/example/2026/2.md").read_text(encoding="utf-8") == "Testo"
