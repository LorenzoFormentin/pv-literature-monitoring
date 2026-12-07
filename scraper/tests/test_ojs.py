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


def test_abstract_requires_explicit_article_markup() -> None:
    adapter = ADAPTERS["ojs"]
    url = "https://journal.invalid/article/view/1"
    title = '<meta name="citation_title" content="Invented article">'
    description = '<meta name="description" content="Generic site description">'
    assert adapter.parse_article(title + description, url).abstract is None

    unlabeled = '<section class="item abstract"><p>Unlabeled summary.</p></section>'
    assert adapter.parse_article(title + unlabeled, url).abstract is None

    section = (
        '<section class="item abstract"><h2>Abstract</h2>'
        "<div><p>Synthetic <em>result</em>.</p><p>Second paragraph.</p></div></section>"
    )
    assert adapter.parse_article(title + section, url).abstract == (
        "Synthetic result. Second paragraph."
    )
    metadata = '<meta name="citation_abstract" content="  Explicit   metadata  ">'
    assert adapter.parse_article(title + section + metadata, url).abstract == "Explicit metadata"


@pytest.mark.parametrize(
    "section",
    [
        '<div class="item abstract"><h2>Plain <em>Language</em> Summary</h2>'
        "<p>A summary for a general audience.</p></div>",
        '<section class="item abstract" aria-label="Plain-language summary">'
        "<p>A summary for a general audience.</p></section>",
    ],
)
def test_plain_language_summary_is_not_an_abstract(section: str) -> None:
    adapter = ADAPTERS["ojs"]
    url = f"{BASE}/article/view/1"
    title = '<meta name="citation_title" content="Invented article">'
    abstract = '<div class="item abstract"><h2>Abstract</h2><p>Technical abstract.</p></div>'
    metadata = '<meta name="citation_abstract" content="Metadata abstract">'

    assert adapter.parse_article(title + section, url).abstract is None
    assert adapter.parse_article(title + section + abstract, url).abstract == "Technical abstract."
    assert adapter.parse_article(title + abstract + section, url).abstract == "Technical abstract."
    assert adapter.parse_article(title + section + abstract + metadata, url).abstract == (
        "Metadata abstract"
    )


def test_italian_article_uses_the_technical_abstract() -> None:
    adapter = ADAPTERS["ojs"]
    url = f"{BASE}/article/view/1"
    title = '<meta name="citation_title" content="Articolo di esempio">'
    lay_summary = (
        '<div class="item abstract"><h2>Riassunto <em>divulgativo</em></h2>'
        "<p>Una sintesi per il pubblico.</p></div>"
    )
    abstract = (
        '<section class="item abstract"><h2>Riassunto:</h2>'
        "<p>Risultati tecnici dello studio.</p></section>"
    )

    assert adapter.parse_article(title + lay_summary, url).abstract is None
    for sections in (lay_summary + abstract, abstract + lay_summary):
        assert adapter.parse_article(title + sections, url).abstract == (
            "Risultati tecnici dello studio."
        )
