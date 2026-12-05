from datetime import date
from pathlib import Path

import pytest

from scraper.adapters import ADAPTERS
from scraper.adapters.base import ParseError

BASE = "https://journal.example.org/index.php/j"
FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text()


def test_table_of_contents() -> None:
    toc = ADAPTERS["ojs"].parse_toc(fixture("ojs_issue.html"), f"{BASE}/issue/current")
    assert toc.issues == [f"{BASE}/issue/view/12"]
    assert toc.articles == [f"{BASE}/article/view/101", f"{BASE}/article/view/102"]


def test_article_metadata() -> None:
    article = ADAPTERS["ojs"].parse_article(fixture("ojs_article.html"), f"{BASE}/article/view/101")
    assert article.title == "A synthetic article"
    assert article.journal == "Example Journal & Review"
    assert article.authors == ["Ada Example", "Bo Sample"]
    assert (article.publication_year, article.publication_date) == (2026, date(2026, 3, 5))
    assert (article.volume, article.issue, article.pages) == ("3", "1", "10-14")
    assert article.pdf_url == f"{BASE}/article/download/101/55"


def test_repeated_spaces_are_removed_from_metadata() -> None:
    html = (
        '<meta name="citation_title" content="  A  spaced&#10; title ">'
        '<meta name="citation_author" content="Ada&nbsp;  Example">'
    )
    article = ADAPTERS["ojs"].parse_article(html, f"{BASE}/article/view/1")
    assert (article.title, article.authors) == ("A spaced title", ["Ada Example"])


def test_a_page_that_is_not_an_article() -> None:
    with pytest.raises(ParseError):
        ADAPTERS["ojs"].parse_article(fixture("ojs_issue.html"), BASE)
