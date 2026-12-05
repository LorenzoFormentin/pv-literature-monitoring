"""Open Journal Systems, a platform many journals run on. Article pages carry the standard
citation_* meta tags. The source URL comes from the request: no journal is hardcoded."""

import re
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from scraper.adapters.base import ArticleMetadata, ParseError, SourceAdapter, Toc

_ARTICLE = re.compile(r"/article/view/[^/]+/?$")  # one more segment is a galley, not an article
_ISSUE = re.compile(r"/issue/view/[^/]+/?$")


class _Page(HTMLParser):
    def __init__(self, html: str) -> None:
        super().__init__()
        self.links: list[str] = []
        self.meta: dict[str, list[str]] = {}
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "a" and values.get("href"):
            self.links.append(values["href"])
        elif tag == "meta" and values.get("name") and (values.get("content") or "").strip():
            content = " ".join(values["content"].split())  # sites leave double spaces
            self.meta.setdefault(values["name"].lower(), []).append(content)


def _date(value: str | None) -> date | None:
    for pattern in ("%Y/%m/%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(value or "", pattern).date()
        except ValueError:
            pass
    return None


class OjsAdapter(SourceAdapter):
    name = "ojs"

    def parse_toc(self, html: str, url: str) -> Toc:
        # shortcut: only the first page of the archive is read (/issue/archive/<n> is not followed),
        # change it when the search window goes back further than the issues on that page.
        host = urlsplit(url).hostname
        links = [urljoin(url, link).split("#")[0] for link in _Page(html).links]
        links = [link for link in dict.fromkeys(links) if urlsplit(link).hostname == host]
        return Toc(
            issues=[link for link in links if _ISSUE.search(urlsplit(link).path)],
            articles=[link for link in links if _ARTICLE.search(urlsplit(link).path)],
        )

    def parse_article(self, html: str, url: str) -> ArticleMetadata:
        meta = _Page(html).meta

        def first(name: str) -> str | None:
            return meta.get(f"citation_{name}", [None])[0]

        title = first("title")
        if not title:
            raise ParseError("no citation_title: not an article page")
        published = first("date") or first("publication_date")
        year = re.match(r"\d{4}", published or "")
        pages = "-".join(p for p in (first("firstpage"), first("lastpage")) if p)
        pdf = first("pdf_url")
        return ArticleMetadata(
            url=url,
            title=title,
            authors=meta.get("citation_author", []),
            journal=first("journal_title"),
            issn=first("issn"),
            publication_year=int(year.group()) if year else None,
            publication_date=_date(published),
            volume=first("volume"),
            issue=first("issue"),
            pages=pages or None,
            doi=first("doi"),
            language=first("language"),
            pdf_url=urljoin(url, pdf) if pdf else None,
        )
