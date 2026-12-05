"""keyword_prefilter (plan 6, node 5): does the text name a monitored product? No model involved.

Whole words, ignoring case and accents; spaces and hyphens are the same thing; a word broken at the
end of a line is put together. Plurals and derived adjectives are not matched (ADR 0013).
"""

import hashlib
import json
import re
import unicodedata
from typing import NamedTuple

_SEPARATORS = re.compile(r"[\s\-‐-―−_*]+")  # _ and *: Markdown emphasis
_BROKEN_WORD = re.compile(r"(?<=\w)[-‐]\s+(?=\w)")


class ProductTerms(NamedTuple):
    product_id: int
    terms: tuple[str, ...]  # active ingredient, brand names, synonyms


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.replace("­", ""))
    text = "".join(char for char in text if not unicodedata.combining(char)).casefold()
    return _SEPARATORS.sub(" ", text).strip()


def find_products(text: str, products: list[ProductTerms]) -> list[dict[str, int | str]]:
    """[{"product_id", "term"}] for every term of every product found in the text."""
    # Both readings of a hyphen at the end of a line: part of the name, or only a line break.
    haystacks = (normalize(text), normalize(_BROKEN_WORD.sub("", text)))
    found = []
    for product in products:
        for term in product.terms:
            needle = normalize(term)
            if not needle:
                continue
            pattern = re.compile(rf"(?<!\w){re.escape(needle)}(?!\w)")
            if any(pattern.search(haystack) for haystack in haystacks):
                found.append({"product_id": product.product_id, "term": term})
    return found


def products_hash(products: list[ProductTerms]) -> str:
    """Fingerprint of the list used, so articles discarded with an older list can be found again."""
    terms = sorted(sorted({normalize(term) for term in product.terms}) for product in products)
    return hashlib.sha256(json.dumps(terms).encode()).hexdigest()
