import pytest

from app.field_values import correction_state, effective_value


@pytest.mark.parametrize(
    ("state", "operator", "expected_state", "expected"),
    [
        (None, None, "inherit", "AI"),
        (None, ["historical"], "set", ["historical"]),
        (None, False, "set", False),
        ("inherit", "previous correction", "inherit", "AI"),
        ("set", "AI", "set", "AI"),
        ("set", ["reviewed"], "set", ["reviewed"]),
        ("cleared", None, "cleared", None),
        ("unknown", None, "unknown", None),
        ("not_applicable", None, "not_applicable", None),
    ],
)
def test_effective_value_preserves_legacy_and_explicit_corrections(
    state, operator, expected_state, expected
):
    assert correction_state(state, operator) == expected_state
    assert effective_value(state, operator, "AI") == expected
