import re
import unicodedata
from urllib.parse import unquote, urlsplit

DOI = re.compile(r"10\.[0-9]{4,}/\S+", re.IGNORECASE | re.ASCII)
SHA256 = re.compile(r"[0-9a-f]{64}", re.IGNORECASE | re.ASCII)


def doi_key(value: str | None) -> str | None:
    value = (value or "").strip()
    if value[:4].lower() == "doi:":
        value = value[4:].strip()
    if any(c.isspace() or not c.isprintable() for c in value):
        return None
    if value.lower().startswith(("http://", "https://")):
        try:
            url = urlsplit(value)
            if url.netloc.lower() not in ("doi.org", "dx.doi.org"):
                return None
            if re.search(r"%(?![0-9a-fA-F]{2})", url.path):
                return None
            value = unquote(url.path.removeprefix("/"), errors="strict")
        except ValueError:
            return None
    if DOI.fullmatch(value) and all(c.isprintable() and not c.isspace() for c in value):
        return value.lower()
    return None


def title_key(value: str | None) -> str | None:
    value = unicodedata.normalize("NFC", (value or "").casefold())
    # Punctuation separates tokens: IL-6 matches IL 6, but neither matches IL6.
    tokens = "".join(" " if unicodedata.category(c).startswith("P") else c for c in value)
    return " ".join(tokens.split()) or None


def sha256_key(value: str | None) -> str | None:
    return value.lower() if value and SHA256.fullmatch(value) else None
