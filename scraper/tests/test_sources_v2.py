"""The adapters of the Zadig and ARS Toscana pilot sources, on invented pages (ADR 0028)."""

from datetime import date
from pathlib import Path

import pytest

from scraper.adapters import ADAPTERS
from scraper.adapters.base import ParseError

FIXTURES = Path(__file__).parent / "fixtures"
NEWS = "https://www.example-news.test"
ARS = "https://www.example-ars.test/docs/documents.html"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text()


def test_the_registry_has_the_pilot_adapters() -> None:
    assert {"ojs", "zadig", "ars_toscana"} <= set(ADAPTERS)


def test_zadig_lists_items_and_pages_newest_first() -> None:
    toc = ADAPTERS["zadig"].parse_toc(fixture("zadig_front.html"), f"{NEWS}/frontpage")
    assert toc.articles == [f"{NEWS}/node/18002", f"{NEWS}/node/18001"]  # no other host, no repeats
    assert toc.issues == [f"{NEWS}/frontpage?page={n}" for n in (1, 2, 40)]


def test_zadig_item() -> None:
    item = ADAPTERS["zadig"].parse_article(fixture("zadig_item.html"), f"{NEWS}/node/18002")
    assert item.title == "Synthetic safety notice A"
    assert item.abstract == "A short invented description of the notice."
    assert (item.publication_year, item.publication_date) == (2026, date(2026, 11, 30))
    assert item.journal == "Pharmaco Vigilance" and item.pdf_url is None and item.authors == []


def test_zadig_page_that_is_not_an_item() -> None:
    with pytest.raises(ParseError):
        ADAPTERS["zadig"].parse_article(
            fixture("zadig_front.html").replace("node-title", "x"), NEWS
        )


def test_ars_lists_reports_and_pages_in_order() -> None:
    toc = ADAPTERS["ars_toscana"].parse_toc(fixture("ars_list.html"), ARS)
    base = "https://www.example-ars.test/docs"
    assert toc.articles == [
        f"{base}/documents/5656-report-on-medicines-2026.html",
        f"{base}/documents/5478-another-report-2025.html",
    ]
    assert toc.issues == [f"{ARS}?start={n}" for n in (20, 40, 120)]  # only this list


def test_ars_report() -> None:
    url = "https://www.example-ars.test/docs/documents/5656-report-on-medicines-2026.html"
    report = ADAPTERS["ars_toscana"].parse_article(fixture("ars_report.html"), url)
    assert report.title == "Report on medicines 2026"
    assert report.authors == ["A. Author"] and report.journal == "Example Agency"
    assert (report.publication_year, report.publication_date) == (2026, date(2026, 10, 26))
    assert report.pdf_url == "https://www.example-ars.test/images/reports/2026/report_02.PDF"
    assert report.abstract is None  # the description repeats the title


def test_ars_report_without_a_date_or_a_heading() -> None:
    adapter = ADAPTERS["ars_toscana"]
    url = "https://www.example-ars.test/docs/documents/1-x.html"
    undated = fixture("ars_report.html").replace("26 Ottobre 2026", "soon")
    report = adapter.parse_article(undated, url)
    assert report.publication_date is None and report.publication_year is None
    with pytest.raises(ParseError):
        adapter.parse_article("<html><body>nothing</body></html>", url)
