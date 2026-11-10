"""Runtime boundary checks; model, AWS, and HTTP clients are replaced locally."""

import io
import json
from unittest.mock import MagicMock

import pytest

import main


@pytest.mark.parametrize("payload", [None, [], "hi", {}, {"prompt": None}, {"prompt": 2}, {"prompt": "  "}])
def test_invalid_payload_never_initializes_a_model(monkeypatch, payload):
    model = MagicMock()
    monkeypatch.setattr(main, "load_model", model)
    with pytest.raises(ValueError):
        main.handler(payload)
    model.assert_not_called()


def test_default_mode_uses_mealmatch_even_when_legacy_gateway_is_configured(monkeypatch):
    monkeypatch.delenv("MEALMATCH_TOOL_MODE", raising=False)
    monkeypatch.setenv("GATEWAY_URL", "https://legacy.example/mcp")
    model = object()
    agent = MagicMock(return_value="Decision Receipt: awaiting donor confirmation")
    agent_factory = MagicMock(return_value=agent)
    gateway = MagicMock()
    monkeypatch.setattr(main, "load_model", lambda: model)
    monkeypatch.setattr(main, "Agent", agent_factory)
    monkeypatch.setattr(main, "_gateway_client", gateway)

    response = main.handler({"prompt": "Find matches"})

    assert response == {"result": "Decision Receipt: awaiting donor confirmation"}
    json.dumps(response)
    from mealmatch import MEALMATCH_TOOLS

    assert agent_factory.call_args.kwargs["tools"] is MEALMATCH_TOOLS
    assert agent_factory.call_args.kwargs["callback_handler"] is None
    agent.assert_called_once_with("Find matches")
    gateway.assert_not_called()


def test_invalid_tool_mode_never_initializes_a_model(monkeypatch):
    monkeypatch.setenv("MEALMATCH_TOOL_MODE", "typo")
    model = MagicMock()
    monkeypatch.setattr(main, "load_model", model)
    with pytest.raises(ValueError, match="MEALMATCH_TOOL_MODE"):
        main.handler({"prompt": "Hello"})
    model.assert_not_called()


def test_explicit_gateway_mode_keeps_context_open_during_invocation(monkeypatch):
    monkeypatch.setenv("MEALMATCH_TOOL_MODE", "gateway")
    gateway = MagicMock()
    gateway.__enter__.return_value = gateway
    gateway.list_tools_sync.return_value = ["gateway-tool"]
    agent = MagicMock(return_value="Gateway response")
    agent_factory = MagicMock(return_value=agent)
    monkeypatch.setattr(main, "load_model", lambda: object())
    monkeypatch.setattr(main, "_gateway_client", lambda: gateway)
    monkeypatch.setattr(main, "Agent", agent_factory)

    assert main.handler({"prompt": "Hello"}) == {"result": "Gateway response"}
    assert agent_factory.call_args.kwargs["tools"] == ["gateway-tool"]
    gateway.__exit__.assert_called_once()


@pytest.mark.parametrize("url", ["", "http://example.com/token", "https://user:secret@example.com/token"])
def test_gateway_auth_rejects_insecure_endpoints(monkeypatch, url):
    monkeypatch.setenv("GATEWAY_TOKEN_ENDPOINT", url)
    request = MagicMock()
    monkeypatch.setattr(main.urllib.request, "urlopen", request)
    with pytest.raises(ValueError, match="HTTPS URL"):
        main._gateway_token()
    request.assert_not_called()


def test_gateway_auth_has_timeout_and_never_exposes_remote_error(monkeypatch):
    monkeypatch.setenv("GATEWAY_TOKEN_ENDPOINT", "https://auth.example/token")
    monkeypatch.setenv("GATEWAY_CLIENT_ID", "demo-client")
    monkeypatch.setenv("GATEWAY_CLIENT_SECRET", "test-secret")
    monkeypatch.delenv("GATEWAY_CLIENT_SECRET_PARAMETER", raising=False)
    request = MagicMock(side_effect=OSError("private token response test-secret"))
    monkeypatch.setattr(main.urllib.request, "urlopen", request)
    with pytest.raises(RuntimeError) as error:
        main._gateway_token()
    assert "test-secret" not in str(error.value)
    assert request.call_args.kwargs["timeout"] == 15


def test_gateway_secret_can_be_loaded_from_securestring(monkeypatch):
    import boto3

    monkeypatch.setenv("GATEWAY_TOKEN_ENDPOINT", "https://auth.example/token")
    monkeypatch.setenv("GATEWAY_CLIENT_ID", "demo-client")
    monkeypatch.setenv("GATEWAY_CLIENT_SECRET_PARAMETER", "/demo/client-secret")
    ssm = MagicMock()
    ssm.get_parameter.return_value = {"Parameter": {"Value": "test-secure-value"}}
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: ssm)
    response = io.BytesIO(b'{"access_token": "test-token"}')
    monkeypatch.setattr(main.urllib.request, "urlopen", lambda *args, **kwargs: response)
    assert main._gateway_token() == "test-token"
    ssm.get_parameter.assert_called_once_with(Name="/demo/client-secret", WithDecryption=True)
