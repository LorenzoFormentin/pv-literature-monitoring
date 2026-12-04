"""Choice between the main element and the whole page. The conversion itself needs crawl4ai and
is verified in the container (ADR 0008)."""

import pytest

from scraper.clean import EXCLUDED_TAGS, choose

PAGE = "menu\n\n" + "article text " * 20


@pytest.mark.parametrize(
    ("main", "expected"),
    [
        ("article text " * 20, "main"),
        ("", "page"),  # no main element
        ("cookie notice", "page"),  # main element that is not the content
    ],
)
def test_main_element_is_used_only_when_it_holds_the_content(main: str, expected: str) -> None:
    assert choose(main, PAGE) == (main if expected == "main" else PAGE).strip()


def test_elements_that_may_hold_the_article_are_not_excluded() -> None:
    assert not {"form", "header", "main", "article"} & set(EXCLUDED_TAGS)
