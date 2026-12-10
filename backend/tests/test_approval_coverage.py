import re

import pytest

from app.approval_coverage import coverage_token, synthetic_approval_enabled
from app.config import Settings


def settings(**overrides):
    return Settings(db_name="test", db_user="test", db_password="test", **overrides)


@pytest.mark.parametrize(
    "flags",
    [
        {},
        {"synthetic_clinical_approval_enabled": True},
        {"synthetic_clinical_approval_enabled": True, "jwt_secret": "short"},
    ],
)
def test_synthetic_approval_gate_is_closed_for_unapproved_configurations(flags):
    assert not synthetic_approval_enabled(settings(**flags))


def test_the_gate_stays_open_while_screening_and_extraction_run():
    """ADR 0029: real cases are approved in DEV, so the AI flags no longer close it."""
    flags = {"screening_enabled": True, "extraction_enabled": True}
    assert synthetic_approval_enabled(
        settings(synthetic_clinical_approval_enabled=True, jwt_secret="x" * 32, **flags)
    )


def test_disclosure_binds_scope_payload_and_coverage():
    original = settings(jwt_secret="x" * 32)
    command = {"expected_version": 1, "fields": {"dose": {"state": "cleared"}}}
    coverage = {"reasons": ["not_clinically_validated"], "catalog_version": "v1"}
    token = coverage_token(original, 1, "user", command, coverage)
    assert re.fullmatch(r"[a-f0-9]{64}", token)
    assert token == coverage_token(original, 1, "user", dict(reversed(command.items())), coverage)
    for candidate in (
        coverage_token(original, 2, "user", command, coverage),
        coverage_token(original, 1, "superadmin", command, coverage),
        coverage_token(original, 1, "user", {**command, "expected_version": 2}, coverage),
        coverage_token(original, 1, "user", command, {**coverage, "catalog_version": "v2"}),
        coverage_token(settings(jwt_secret="y" * 32), 1, "user", command, coverage),
    ):
        assert candidate != token
