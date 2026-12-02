import io
import json
import urllib.error

import pytest

from llm.openrouter import OpenRouterProvider


def test_openrouter_provider_requires_api_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    provider = OpenRouterProvider(model="test/model:free")

    with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
        provider.call("system", "prompt")


def test_openrouter_provider_sends_request_and_returns_message(fake_urlopen):
    fake_urlopen.body = {"choices": [{"message": {"content": "Model reply"}}]}
    provider = OpenRouterProvider(model="test/model:free", api_key="sk-test-key")

    reply = provider.call("System prompt", "User prompt")

    request = fake_urlopen.sent_requests[0]
    payload = json.loads(request.data)
    assert reply == "Model reply"
    assert request.full_url == "https://openrouter.ai/api/v1/chat/completions"
    assert request.get_header("Authorization") == "Bearer sk-test-key"
    assert payload["model"] == "test/model:free"
    assert payload["messages"] == [
        {"role": "system", "content": "System prompt"},
        {"role": "user", "content": "User prompt"},
    ]


def test_openrouter_provider_raises_when_there_is_no_answer(fake_urlopen):
    fake_urlopen.body = {"error": "no choices"}
    provider = OpenRouterProvider(model="test/model:free", api_key="sk-test-key")

    with pytest.raises(RuntimeError, match="no choices"):
        provider.call("system", "prompt")


def test_openrouter_provider_raises_runtime_error_for_http_error(fake_urlopen):
    fake_urlopen.error = urllib.error.HTTPError(
        "https://openrouter.ai",
        429,
        "Too Many Requests",
        {},
        io.BytesIO(b"rate limited"),
    )
    provider = OpenRouterProvider(model="test/model:free", api_key="sk-test-key")

    with pytest.raises(RuntimeError, match="HTTP 429"):
        provider.call("system", "prompt")


def test_openrouter_provider_raises_runtime_error_for_network_error(fake_urlopen):
    fake_urlopen.error = urllib.error.URLError("no connection")
    provider = OpenRouterProvider(model="test/model:free", api_key="sk-test-key")

    with pytest.raises(RuntimeError, match="no connection"):
        provider.call("system", "prompt")
