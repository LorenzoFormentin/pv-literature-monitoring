import pytest
from fakes import FakeEmbeddings, FakeLLM

from agent.check_azure import check
from agent.providers import Outcome


def test_the_manual_check_reports_both_calls(capsys: pytest.CaptureFixture[str]) -> None:
    assert check(FakeLLM({"colour": "blue"}), FakeEmbeddings())
    assert not check(FakeLLM(Outcome.NOT_CONFIGURED), FakeEmbeddings())
    out = capsys.readouterr().out
    assert "colour='blue'" in out and "LLM: FAILED, not_configured" in out
