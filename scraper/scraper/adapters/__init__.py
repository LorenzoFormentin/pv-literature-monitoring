from scraper.adapters.base import SourceAdapter
from scraper.adapters.ojs import OjsAdapter

# TODO(info-mancante): adapters for the pilot sources, once their URLs are confirmed.
ADAPTERS: dict[str, SourceAdapter] = {adapter.name: adapter for adapter in (OjsAdapter(),)}
