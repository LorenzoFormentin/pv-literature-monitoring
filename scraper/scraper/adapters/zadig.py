"""Pharmaco Vigilance (Zadig), a Drupal 7 site: the front page lists news items (`/node/<id>`) in
pages `?page=N`. An item page has a title, the date of the post and a short description, no PDF;
the page itself is the text (ADR 0028)."""

import re
from datetime import date, datetime
from urllib.parse import urlsplit

from scraper.adapters._html import Page, absolute_links, number_in
from scraper.adapters.base import ArticleMetadata, ParseError, SourceAdapter, Toc

_NODE = re.compile(r"^/node/\d+/?$")
_PAGE = re.compile(r"[?&]page=(\d+)")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_SITE = re.compile(r"\s*\|\s*Pharmaco Vigilance\s*$")


class ZadigAdapter(SourceAdapter):
    name = "zadig"

    def parse_toc(self, html: str, url: str) -> Toc:
        links = absolute_links(Page(html), url)
        pages = {link: number_in(link, _PAGE) for link in links if urlsplit(link).query}
        return Toc(
            # newest first: page 1 is the one after the front page, the last page is the oldest
            issues=sorted((link for link, n in pages.items() if n is not None), key=pages.get),
            articles=[link for link in links if _NODE.match(urlsplit(link).path)],
        )

    def parse_article(self, html: str, url: str) -> ArticleMetadata:
        page = Page(
            html, classes=("node-title", "submitted", "field-name-field-feed-item-description")
        )
        title = page.texts.get("node-title") or _SITE.sub("", page.title).strip()
        posted = _DATE.search(page.texts.get("submitted", ""))
        if "node-title" not in page.texts or not title:
            raise ParseError("no news item title: not a news item page")
        published: date | None = (
            datetime.strptime(posted.group(), "%Y-%m-%d").date() if posted else None
        )
        return ArticleMetadata(
            url=url,
            title=title,
            abstract=page.texts.get("field-name-field-feed-item-description") or None,
            journal="Pharmaco Vigilance",
            publication_year=published.year if published else None,
            publication_date=published,
        )
