from datetime import timedelta

import pytest

from txagent.mcp_tools import request_timeout

VARIABLE = "TXAGENT_MCP_REQUEST_TIMEOUT_SECONDS"


def test_request_timeout_default_and_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(VARIABLE, raising=False)
    assert request_timeout() == timedelta(seconds=10)
    monkeypatch.setenv(VARIABLE, "30")
    assert request_timeout() == timedelta(seconds=30)


@pytest.mark.parametrize("value", ["0", "301", "1.5", "", "invalid"])
def test_request_timeout_rejects_invalid_values(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(VARIABLE, value)
    with pytest.raises(ValueError, match=VARIABLE):
        request_timeout()
