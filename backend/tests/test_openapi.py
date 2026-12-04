import json
from pathlib import Path

from app.main import app

SCHEMA = Path(__file__).parents[2] / "frontend" / "openapi.json"


def test_frontend_schema_matches_the_api() -> None:
    """The frontend types come from this file: regenerate it if this fails (frontend/CLAUDE.md)."""
    assert json.loads(SCHEMA.read_text()) == json.loads(json.dumps(app.openapi()))
