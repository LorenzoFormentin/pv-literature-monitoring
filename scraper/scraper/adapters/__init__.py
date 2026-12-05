from scraper.adapters.base import SourceAdapter
from scraper.adapters.ojs import OjsAdapter

# The first pilot source needs no adapter of its own: it uses "ojs" (ADR 0011). A source gets one
# only for differences seen on its pages. TODO(info-mancante): the other pilot sources.
ADAPTERS: dict[str, SourceAdapter] = {adapter.name: adapter for adapter in (OjsAdapter(),)}
