"""The product names below are invented."""

import pytest

from agent.prefilter import ProductTerms, find_products, products_hash

PRODUCTS = [
    ProductTerms(1, ("examplamine", "Fictozen Forte")),
    ProductTerms(2, ("città-mab",)),
]


def found(text: str) -> list[tuple[int, str]]:
    return [(match["product_id"], match["term"]) for match in find_products(text, PRODUCTS)]


@pytest.mark.parametrize(
    "text",
    [
        "Treated with EXAMPLAMINE.",
        "Treated with **examplamine**, then discharged",
        "Treated with exam-\nplamine daily",
        "Treated with exam­plamine",
    ],
)
def test_a_term_is_found_however_it_is_printed(text: str) -> None:
    assert found(text) == [(1, "examplamine")]


def test_spaces_hyphens_and_accents_do_not_matter() -> None:
    assert found("fictozen-forte and CITTA MAB") == [(1, "Fictozen Forte"), (2, "città-mab")]
    assert found("Città-\nMab") == [(2, "città-mab")]


def test_only_whole_words_count() -> None:
    assert found("nonexamplamine, examplamines, Fictozen alone") == []
    assert find_products("anything", [ProductTerms(3, ("  ",))]) == []


def test_the_hash_follows_the_list_not_its_order_or_case() -> None:
    reordered = [
        ProductTerms(9, ("CITTÀ-MAB",)),
        ProductTerms(8, ("fictozen forte", "Examplamine")),
    ]
    assert products_hash(reordered) == products_hash(PRODUCTS)
    assert products_hash(PRODUCTS[:1]) != products_hash(PRODUCTS)
