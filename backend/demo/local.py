"""Local stand-ins for the scraper, the OCR, the model and the embeddings: no network (T33).

They implement the same interfaces the agent uses (`Scraper`, `OcrClient`, `LLMProvider`,
`EmbeddingProvider`), so the real graph, screening, extraction, indexing and T32 similarity run on
the invented articles of `demo.data`.
"""

import hashlib
import math
import re
import unicodedata
from datetime import date, timedelta
from pathlib import Path

from agent.prompt_registry import RenderedPrompt
from agent.providers import CallInfo, EmbeddingResult, LLMError, LLMOutput, LLMResult, Outcome
from app.ocr import Block, ExtractedText, Location, Page
from app.scraper_client import ArticleMetadata, Download, SourceRef, Toc
from demo.data import BASE, DemoArticle

MODEL = "demo-local"  # what the audit trail shows as the model: never a real deployment
SPACE = "demo-local-hash-v1"  # vector space of the local embeddings, apart from any real one
PAGE = Page(number=1, width=595, height=842)


def article_url(article: DemoArticle) -> str:
    return f"{BASE}{article.key}"


def _text(article: DemoArticle) -> str:
    return "\n\n".join(article.blocks)


class DemoScraper:
    """Lists the articles of one demo run and "downloads" their text as the original."""

    def __init__(self, root: Path, articles: list[DemoArticle], year: int) -> None:
        self.root = root
        self.articles = {article_url(article): article for article in articles}
        self.year = year

    def toc(self, source: SourceRef, url: str) -> Toc:
        return Toc(consulted_url=url, issues=[], articles=list(self.articles))

    def article(self, source: SourceRef, url: str) -> ArticleMetadata:
        item = self.articles[url]
        return ArticleMetadata(
            title=item.title,
            abstract=item.abstract,
            authors=item.authors,
            journal=item.journal,
            publication_year=self.year,
            doi=item.doi,
            pdf_url=f"{url}.pdf",
        )

    def download(
        self, source: SourceRef, url: str, folder: str, year: int, article_id: int, kind: str
    ) -> Download:
        relative = f"raw/{folder}/{year}/{article_id}.{kind}"
        # shortcut: the "original" is the plain text, not a real PDF; enough for the demo screens.
        data = _text(self.articles[url.removesuffix(".pdf")]).encode()
        target = self.root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return Download(
            consulted_url=url,
            path=relative,
            sha256=hashlib.sha256(data).hexdigest(),
            size=len(data),
        )


class DemoOcr:
    """One block per paragraph, stacked on page 1, so passages show a page and a position."""

    def extract(self, pdf: Path) -> ExtractedText:
        paragraphs = pdf.read_text(encoding="utf-8").split("\n\n")
        return ExtractedText(
            engine="demo-local",
            pages=[PAGE],
            blocks=[
                Block(
                    index=index,
                    label="text",
                    text=text,
                    locations=[
                        Location(
                            page=1, left=56, top=80 + 90 * index, right=539, bottom=150 + 90 * index
                        )
                    ],
                )
                for index, text in enumerate(paragraphs)
            ],
        )


class DemoLLM:
    """The scripted answer of each demo article, recognised by its first text block."""

    def __init__(
        self,
        articles: list[DemoArticle],
        fields: list[tuple[str, str | None]],
        discovered: dict[str, date],
    ) -> None:
        self.articles = articles
        self.fields = fields  # active case_schema fields as (key, derived_from)
        self.discovered = discovered  # article key -> day of discovery, for relative dates

    def _value(self, article: DemoArticle, value: str) -> str:
        if value.startswith("@-"):
            return (self.discovered[article.key] - timedelta(days=int(value[2:]))).isoformat()
        return value

    def _answer(self, article: DemoArticle, stage: str) -> dict:
        if stage == "screening":
            return article.screening
        return {
            "cases": [
                {
                    "fields": [
                        {
                            "key": key,
                            "value": self._value(article, case.values[key][0])
                            if key in case.values
                            else None,
                            "passages": [case.values[key][1]]
                            if key in case.values and case.values[key][1] is not None
                            else [],
                        }
                        for key, _ in self.fields
                    ]
                }
                for case in article.cases
            ]
        }

    def generate[T: LLMOutput](
        self, prompt: RenderedPrompt, input_text: str, output_model: type[T]
    ) -> LLMResult[T]:
        [article] = [a for a in self.articles if f"[0] {a.blocks[0]}" in input_text]
        stage = "screening" if output_model.__name__ == "ScreeningOutput" else "cases"
        info = {
            "model": MODEL,
            "prompt_version": prompt.version,
            "input_hash": hashlib.sha256(input_text.encode()).hexdigest(),
            "attempts": 1,
        }
        if stage == "screening" and article.screening == "fail":
            raise LLMError(
                Outcome.UNAVAILABLE, "demo: the service does not answer", CallInfo(**info)
            )
        return LLMResult(output=output_model.model_validate(self._answer(article, stage)), **info)


def _words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9]+", plain)


class DemoEmbeddings:
    """Deterministic bag of words: each word and pair of letters adds to a hashed coordinate.

    Texts that share words get a high cosine, unrelated texts a low one. With `fail` every call
    raises, as an unreachable service would (T32 then records "Not computed").
    """

    def __init__(self, dimensions: int, fail: bool = False) -> None:
        self.dimensions = dimensions
        self.fail = fail

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for word in _words(text):
            features = [word] + [word[i : i + 3] for i in range(max(len(word) - 2, 0))]
            for weight, feature in zip([1.0] + [0.3] * len(features), features, strict=False):
                digest = hashlib.sha256(feature.encode()).digest()
                index = int.from_bytes(digest[:4], "big") % self.dimensions
                vector[index] += weight if digest[4] % 2 else -weight
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]

    def embed(self, texts: list[str]) -> EmbeddingResult:
        if self.fail:
            raise LLMError(
                Outcome.UNAVAILABLE, "demo: the service does not answer", CallInfo(model=MODEL)
            )
        return EmbeddingResult(
            vectors=[self._vector(text) for text in texts], model=MODEL, attempts=1
        )
