from scraper.adapters.ars_toscana import ArsToscanaAdapter
from scraper.adapters.base import SourceAdapter
from scraper.adapters.ojs import OjsAdapter
from scraper.adapters.zadig import ZadigAdapter

# A source gets an adapter of its own only for differences seen on its pages (ADR 0011, ADR 0028).
ADAPTERS: dict[str, SourceAdapter] = {
    adapter.name: adapter for adapter in (OjsAdapter(), ZadigAdapter(), ArsToscanaAdapter())
}
