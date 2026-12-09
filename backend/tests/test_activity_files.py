import os
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from docx import Document

from app.activity_files import publish, verified_bytes
from app.activity_render import SnapshotDocument, document_bytes
from app.models import ActivityExportArtifact


def test_empty_interval_word_and_safe_filter_text() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    sample = SnapshotDocument.model_validate(
        {
            "schema_version": 2,
            "projection_version": 1,
            "snapshot_id": 1,
            "captured_at": start,
            "scope": {
                "kind": "date_range",
                "role": "user",
                "version": 1,
                "requested_at": start,
                "start": start,
                "end": start + timedelta(days=1),
                "filters": {"category": True, "q": "\x01"},
            },
            "coverage": {"channel": "export", "event_time": "insertion", "time_zone": "UTC"},
            "events": [],
            "run": None,
        }
    )
    word = Document(BytesIO(document_bytes(sample, "word")))
    paragraphs = [line.text for line in word.paragraphs]
    assert "Authorized events (0)" in paragraphs
    assert "Q filter: \ufffd" in paragraphs
    assert "Category filter applied (value intentionally omitted)." in paragraphs
    with pytest.raises(ValueError, match="Unsupported"):
        document_bytes(sample, "json")


def test_activity_files_reject_traversal_and_verify_bytes(tmp_path) -> None:
    key, size, digest = publish(tmp_path, "json", b'{"ok":true}')
    report = ActivityExportArtifact(format="json", storage_key=key, size=size, sha256=digest)
    assert verified_bytes(tmp_path, report) == b'{"ok":true}'
    report.storage_key = f"../{key}"
    with pytest.raises(OSError):
        verified_bytes(tmp_path, report)
    report.storage_key = key
    report.size = size + 1
    with pytest.raises(OSError):
        verified_bytes(tmp_path, report)


@pytest.mark.skipif(os.name == "nt", reason="Requires POSIX symlink and FIFO")
def test_activity_files_reject_symlink_and_fifo(tmp_path) -> None:
    key, size, digest = publish(tmp_path, "json", b'{"ok":true}')
    path = tmp_path / "activity-exports" / key
    other = tmp_path / "different.json"
    other.write_bytes(b'{"ok":true}')
    path.unlink()
    path.symlink_to(other)
    report = ActivityExportArtifact(format="json", storage_key=key, size=size, sha256=digest)
    with pytest.raises(OSError):
        verified_bytes(tmp_path, report)
    path.unlink()
    os.mkfifo(path)
    with pytest.raises(OSError):
        verified_bytes(tmp_path, report)
