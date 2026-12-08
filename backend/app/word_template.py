"""Versioned presentation of approved clinical snapshots."""

import hashlib
import json
from pathlib import Path

from docx import Document

TEMPLATE_VERSION = "prototype-v1"
_MISSING = {"cleared": "Removed", "unknown": "Unknown", "not_applicable": "Not applicable"}
_CITATION = {
    "title": "Title",
    "authors": "Authors",
    "journal": "Journal",
    "year": "Year",
    "volume": "Volume",
    "pages": "Pages",
    "doi": "DOI",
    "citation_url": "Citation link",
}


def template_digest() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _formatted(value, correction: str = "inherit") -> str:  # noqa: ANN001
    if value is None:
        return _MISSING.get(correction, "Not reported")
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return ", ".join(value)
    return json.dumps(value, ensure_ascii=False)


def render(path: Path, sheet: dict, decision: dict) -> None:
    document = Document()
    document.add_heading("Literature Monitoring · Prototype case report", 0)
    document.add_paragraph(f"Case AE-{decision['case_id']:04d}")
    document.add_paragraph(
        f"Approved {decision['timestamp']} · Authenticated role: {decision['role']}"
    )
    document.add_paragraph(
        f"Sheet {decision['version']} · Schema {decision['schema']} · Template {TEMPLATE_VERSION}"
    )
    document.add_heading("Citation", level=1)
    for key, label in _CITATION.items():
        document.add_paragraph(f"{label}: {_formatted(sheet['citation'].get(key))}")
    current = None
    for field in sheet["fields"]:
        definition = field["definition"]
        if definition["section"] != current:
            current = definition["section"]
            document.add_heading(current, level=1)
        document.add_paragraph(
            f"{definition['label']}: {_formatted(field['value'], field['correction'])}"
        )
        source = (
            field["ai_passage"] if field["correction"] == "inherit" else field["operator_passage"]
        )
        for block in source if isinstance(source, list) else []:
            if isinstance(block, dict) and isinstance(block.get("block_index"), int):
                locations = block.get("locations")
                pages = (
                    sorted(
                        {
                            item["page"]
                            for item in locations
                            if isinstance(item, dict) and type(item.get("page")) is int
                        }
                    )
                    if isinstance(locations, list)
                    else []
                )
                reference = f"Article text block {block['block_index']}"
                if pages:
                    reference += " · Page " + ", ".join(map(str, pages))
                document.add_paragraph(reference)
    document.save(path)
