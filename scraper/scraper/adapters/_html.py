"""Small HTML helper shared by the adapters: links, meta tags, the <title> and the text of the first
element carrying each class that was asked for. Standard library only."""

import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

_VOID = {"meta", "link", "img", "br", "hr", "input", "source", "area", "base", "col", "wbr"}


class Page(HTMLParser):
    def __init__(
        self, html: str, classes: tuple[str, ...] = (), tags: tuple[str, ...] = ()
    ) -> None:
        super().__init__()
        self.links: list[str] = []
        self.meta: dict[str, str] = {}  # name or property -> first content
        self.title = ""
        self.texts: dict[str, str] = {}  # class or tag -> text of its first element
        self._wanted = set(classes) | set(tags)
        self._stack: list[tuple[str, set[str]]] = []
        self._capturing: dict[str, int] = {}  # key -> depth of the element being read
        self._buffers: dict[str, list[str]] = {}
        self._in_title = False
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        keys = (set((values.get("class") or "").split()) | {tag}) & self._wanted
        if tag == "a" and values.get("href"):
            self.links.append(values["href"])
        elif tag == "meta":
            key = (values.get("name") or values.get("property") or "").lower()
            content = " ".join((values.get("content") or "").split())
            if key and content:
                self.meta.setdefault(key, content)
        elif tag == "title":
            self._in_title = True
        if tag in _VOID:
            return
        self._stack.append((tag, keys))
        for key in keys:
            if key not in self.texts and key not in self._capturing:
                self._capturing[key] = len(self._stack)
                self._buffers[key] = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        for depth in range(len(self._stack), 0, -1):
            if self._stack[depth - 1][0] == tag:
                for key, start in list(self._capturing.items()):
                    if start >= depth:
                        self.texts[key] = " ".join("".join(self._buffers.pop(key)).split())
                        del self._capturing[key]
                del self._stack[depth - 1 :]
                break

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        for key in self._capturing:
            self._buffers[key].append(data)


def absolute_links(page: Page, url: str) -> list[str]:
    """Links of the page on the same host, absolute, without fragment or repeats, in page order."""
    host = urlsplit(url).hostname
    links = [urljoin(url, link).split("#")[0] for link in page.links]
    return [link for link in dict.fromkeys(links) if urlsplit(link).hostname == host]


def number_in(url: str, pattern: str) -> int | None:
    found = re.search(pattern, url)
    return int(found.group(1)) if found else None
