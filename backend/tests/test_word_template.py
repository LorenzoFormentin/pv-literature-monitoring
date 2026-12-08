from docx import Document

from app.word_template import render


def test_word_uses_approved_fields_without_restoring_removed_ai_values(tmp_path):
    path = tmp_path / "report.docx"
    fields = [
        {
            "definition": {"section": "Suspect active substance", "label": label},
            "value": value,
            "ai_value": "original AI value",
            "correction": state,
            "ai_passage": None,
            "operator_passage": None,
        }
        for label, value, state in [("Dose", "5 mg", "set"), ("Frequency", None, "cleared")]
    ]
    render(
        path,
        {"citation": {"title": "Synthetic citation"}, "fields": fields},
        {"case_id": 1, "version": 2, "role": "user", "timestamp": "2026-12-08", "schema": "test"},
    )
    content = "\n".join(paragraph.text for paragraph in Document(path).paragraphs)
    assert "Dose: 5 mg" in content
    assert "Frequency: Removed" in content
    assert "original AI value" not in content
