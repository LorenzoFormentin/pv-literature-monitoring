"""Register the DEV pilot sources and example products through the API, as Super admin, so every
change is audited like one made in Settings. Safe to run again: what exists is left alone.
Reads DEMO_PASSPHRASE and BACKEND_PORT from infra/.env and never prints the passphrase (ADR 0028).
A BACKEND_PORT in the environment wins, so a separate local stack can be seeded (T28, infra/README.md)."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

ENV = Path(__file__).resolve().parent.parent / ".env"

SOURCES = [
    {
        "name": "Rassegna di Patologia dell'Apparato Respiratorio (AIPO)",
        "url": "https://www.aiporassegna.it/issue/archive",
        "source_type": "journal",
        "adapter": "ojs",
    },
    {
        "name": "Pharmaco Vigilance (Zadig)",
        "url": "https://www.pharmaco-vigilance.eu/frontpage",
        "source_type": "news",
        "adapter": "zadig",
        "active": False,  # off for now: its robots.txt asks for 10 s between requests (ADR 0030)
    },
    {
        "name": "ARS Toscana documents",
        "url": "https://www.ars.toscana.it/pubblicazioni-ns/documenti.html",
        "source_type": "bulletin",
        "adapter": "ars_toscana",
    },
]
# Examples for the demo: the real list is kept in Settings.
PRODUCTS = ["amiodarone", "sotalol", "prednisone"]


def read_env() -> dict[str, str]:
    values = {}
    for line in ENV.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    return values


def main() -> int:
    if not ENV.exists():
        print("infra/.env not found: copy infra/.env.example first", file=sys.stderr)
        return 1
    env = read_env()
    if os.environ.get("BACKEND_PORT"):
        env["BACKEND_PORT"] = os.environ["BACKEND_PORT"]
    base = f"http://127.0.0.1:{env.get('BACKEND_PORT', '8000')}"
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(CookieJar())
    )

    def call(method: str, path: str, body: dict | None = None):
        request = urllib.request.Request(
            base + path,
            data=json.dumps(body).encode() if body is not None else None,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with opener.open(request, timeout=30) as response:
                return json.loads(response.read() or "null")
        except urllib.error.HTTPError as error:
            print(
                f"{method} {path} failed: HTTP {error.code} {error.read()[:200]!r}",
                file=sys.stderr,
            )
            raise SystemExit(1) from None
        except urllib.error.URLError as error:
            print(f"Backend not reachable at {base}: {error.reason}", file=sys.stderr)
            raise SystemExit(1) from None

    call(
        "POST",
        "/auth/login",
        {"passphrase": env.get("DEMO_PASSPHRASE", ""), "role": "superadmin"},
    )
    known_urls = {s["url"] for s in call("GET", "/sources")}
    for source in SOURCES:
        if source["url"] in known_urls:
            print(f"source exists: {source['name']}")
            continue
        call("POST", "/sources", {**source, "access_type": "open_access", "active": True, **source})
        print(f"source added ({'active' if source.get('active', True) else 'inactive'}): {source['name']}")
    known = {p["active_ingredient"].casefold() for p in call("GET", "/products")}
    for name in PRODUCTS:
        if name.casefold() in known:
            print(f"product exists: {name}")
            continue
        call(
            "POST",
            "/products",
            {"active_ingredient": name, "brand_names": [], "synonyms": []},
        )
        print(f"product added: {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
