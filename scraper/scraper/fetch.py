"""Access to the source websites: only the host of the configured source, only public addresses,
robots.txt respected, one request at a time per host with a pause in between."""

import asyncio
import ipaddress
import os
import socket
import time
from collections import defaultdict
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from scraper.clean import to_markdown

USER_AGENT = "LiteratureMonitoring/0.1 (DEV prototype)"
# Both can be changed from infra/.env (SCRAPER_MIN_DELAY_SECONDS, SCRAPER_TIMEOUT_SECONDS). The
# Crawl-delay of a robots.txt, when higher than the pause, is still kept (ADR 0007, ADR 0030).
MIN_DELAY_SECONDS = float(os.environ.get("SCRAPER_MIN_DELAY_SECONDS", "1"))
MAX_BYTES = 50 * 1024 * 1024
TIMEOUT_SECONDS = float(os.environ.get("SCRAPER_TIMEOUT_SECONDS", "60"))


class FetchError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def check_url(url: str, host: str) -> None:
    """Refuse anything but http(s) on the source's own host resolving to public addresses."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or parts.hostname != host or parts.username:
        raise FetchError(422, f"URL outside the source: {url}")
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except OSError:
        raise FetchError(502, f"Cannot resolve {host}") from None
    if not all(ipaddress.ip_address(address).is_global for address in addresses):
        raise FetchError(422, f"{host} is not a public address")


async def _download(client: httpx.AsyncClient, url: str, host: str) -> tuple[int, str, bytes]:
    """(status, final URL, body), checking every redirect."""
    for _ in range(6):
        await asyncio.to_thread(check_url, url, host)
        async with client.stream("GET", url) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["location"])
                continue
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise FetchError(413, "The document is larger than 50 MB")
            return response.status_code, url, bytes(body)
    raise FetchError(502, "Too many redirects")


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT_SECONDS)


class Politeness:
    def __init__(self) -> None:
        self.robots: dict[str, RobotFileParser] = {}
        self.locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.last: dict[str, float] = {}

    async def rules(self, url: str, host: str) -> RobotFileParser:
        origin = "{0.scheme}://{0.netloc}".format(urlsplit(url))
        if origin not in self.robots:
            async with _client() as client:
                status, _, body = await _download(client, f"{origin}/robots.txt", host)
            if status >= 500:
                raise FetchError(502, f"robots.txt of {host} answered {status}")
            rules = RobotFileParser()
            rules.parse(body.decode(errors="replace").splitlines() if status == 200 else [])
            self.robots[origin] = rules
        return self.robots[origin]

    async def wait(self, url: str, host: str) -> None:
        """Call with the host lock held: check robots.txt, then keep the pause between requests."""
        await asyncio.to_thread(check_url, url, host)
        rules = await self.rules(url, host)
        if not rules.can_fetch(USER_AGENT, url):
            raise FetchError(403, f"robots.txt does not allow {url}")
        delay = max(MIN_DELAY_SECONDS, float(rules.crawl_delay(USER_AGENT) or 0))
        await asyncio.sleep(max(0.0, self.last.get(host, 0) + delay - time.monotonic()))
        self.last[host] = time.monotonic()


politeness = Politeness()


async def get_file(url: str, host: str) -> bytes:
    async with politeness.locks[host]:
        await politeness.wait(url, host)
        try:
            async with _client() as client:
                status, _, body = await _download(client, url, host)
        except httpx.HTTPError as error:
            raise FetchError(502, f"Download failed: {type(error).__name__}") from None
    if status != 200:
        raise FetchError(502, f"The source answered {status}")
    return body


async def render(url: str, host: str) -> tuple[str, str, str]:
    """(final URL, HTML, cleaned Markdown) of a page loaded in the headless browser."""
    # Imported here: only the container has the browser, and tests replace this function.
    from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig

    async with politeness.locks[host]:
        await politeness.wait(url, host)
        browser = BrowserConfig(headless=True, user_agent=USER_AGENT, verbose=False)
        run = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, page_timeout=TIMEOUT_SECONDS * 1000)
        async with AsyncWebCrawler(config=browser) as crawler:
            result = await crawler.arun(url=url, config=run)
            markdown = await to_markdown(crawler, result.html) if result.success else ""
    if not result.success or (result.status_code or 200) >= 400:
        raise FetchError(502, f"The page could not be loaded (status {result.status_code})")
    final = result.redirected_url or url
    # shortcut: the browser follows redirects by itself, so the host is checked on arrival and the
    # content discarded; intercept requests if sources ever become untrusted.
    await asyncio.to_thread(check_url, final, host)
    return final, result.html, markdown
