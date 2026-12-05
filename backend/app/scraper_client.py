"""The only door from the backend to the scraper service (for now: which adapters exist)."""

import httpx
from pydantic import TypeAdapter, ValidationError

from app.config import Settings

TIMEOUT_SECONDS = 5


class ScraperUnavailable(Exception):
    pass


def list_adapters() -> list[str]:
    try:
        response = httpx.get(f"{Settings().scraper_url}/adapters", timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        return TypeAdapter(list[str]).validate_python(response.json())
    except (httpx.HTTPError, ValueError, ValidationError) as error:
        raise ScraperUnavailable from error
