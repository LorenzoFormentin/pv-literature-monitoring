"""Markup of Open Journal Systems 3.1 with a custom theme, as seen on the first pilot source
(ADR 0011). The pages are synthetic."""

from pathlib import Path

from scraper.adapters import ADAPTERS

BASE = "https://journal.example.org"
FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_archive_lists_the_issues_of_its_first_page() -> None:
    # The archive URL redirects to a localized path; the next archive page is not followed.
    toc = ADAPTERS["ojs"].parse_toc(fixture("ojs31_archive.html"), f"{BASE}/issue/archivio")
    assert toc.issues == [f"{BASE}/issue/view/22", f"{BASE}/issue/view/21"]
    assert toc.articles == []


def test_the_pdf_of_a_whole_issue_is_neither_an_issue_nor_an_article() -> None:
    toc = ADAPTERS["ojs"].parse_toc(fixture("ojs31_issue.html"), f"{BASE}/issue/view/22")
    assert toc.issues == []
    assert toc.articles == [f"{BASE}/article/view/201", f"{BASE}/article/view/202"]


def test_article_with_a_year_only_date_and_no_doi() -> None:
    url = f"{BASE}/article/view/201"
    article = ADAPTERS["ojs"].parse_article(fixture("ojs31_article.html"), url)
    assert article.title == "An invented review of nothing"
    assert article.authors == ["Ada Example", "Bo Sample"]
    # A year is never completed into a date, and DC.Date.* and the visible date are not used.
    assert (article.publication_year, article.publication_date) == (2025, None)
    assert (article.doi, article.issue, article.pages) == (None, None, None)
    assert article.language == "it"
    assert article.pdf_url == f"{BASE}/article/download/201/900"
