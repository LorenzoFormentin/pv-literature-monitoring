"""ARS Toscana, a Joomla site: the page `documenti.html` lists reports
(`/<section>/<id>-<slug>.html`) in pages `?start=N`. A report page has a title, "Data pubblicazione"
and a link to the PDF (ADR 0028)."""

import re
from datetime import date
from urllib.parse import urljoin, urlsplit

from scraper.adapters._html import Page, absolute_links, number_in
from scraper.adapters.base import ArticleMetadata, ParseError, SourceAdapter, Toc

_REPORT = re.compile(r"/\d+-[^/]+\.html$")
_START = re.compile(r"[?&]start=(\d+)")
_PUBLISHED = re.compile(r"Data pubblicazione:\s*(?:<[^>]+>\s*)*(\d{1,2})\s+([A-Za-zì]+)\s+(\d{4})")
_MONTHS = {
    name: number
    for number, name in enumerate(
        (
            "gennaio febbraio marzo aprile maggio giugno "
            "luglio agosto settembre ottobre novembre dicembre"
        ).split(),
        1,
    )
}


def _published(html: str) -> date | None:
    found = _PUBLISHED.search(html)
    month = _MONTHS.get(found.group(2).casefold()) if found else None
    if not found or not month:
        return None
    try:
        return date(int(found.group(3)), month, int(found.group(1)))
    except ValueError:
        return None


class ArsToscanaAdapter(SourceAdapter):
    name = "ars_toscana"

    def parse_toc(self, html: str, url: str) -> Toc:
        links = absolute_links(Page(html), url)
        path = urlsplit(url).path
        pages = {
            link: number_in(link, _START)
            for link in links
            if urlsplit(link).path == path and urlsplit(link).query
        }
        return Toc(
            issues=sorted((link for link, n in pages.items() if n is not None), key=pages.get),
            articles=[link for link in links if _REPORT.search(urlsplit(link).path)],
        )

    def parse_article(self, html: str, url: str) -> ArticleMetadata:
        page = Page(html, tags=("h1",))
        title = page.texts.get("h1")
        if not title:
            raise ParseError("no heading: not a report page")
        published = _published(html)
        pdf = next(
            (link for link in absolute_links(page, url) if link.lower().endswith(".pdf")), None
        )
        description = page.meta.get("og:description")
        return ArticleMetadata(
            url=url,
            title=title,
            abstract=description if description and description.strip() != title else None,
            authors=[page.meta["author"]] if page.meta.get("author") else [],
            journal=page.meta.get("og:site_name"),
            publication_year=published.year if published else None,
            publication_date=published,
            pdf_url=urljoin(url, pdf) if pdf else None,
        )
