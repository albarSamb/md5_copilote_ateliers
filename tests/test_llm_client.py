"""LLM client against a fake HTTP server (httpx.MockTransport): no real network call."""

import json

import httpx
import pytest

from app.llm.client import MAX_RETRY_WAIT_SECONDS, LLMError, OpenAICompatibleClient, parse_reply

API_KEY = "test-key-not-real"


def _completion(content="Bonjour", tool_calls=None, tokens=42):
    message = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return {"choices": [{"message": message}], "usage": {"total_tokens": tokens}}


class FakeServer:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def _client(server, api_key=API_KEY, max_retries=3):
    sleeps = []
    client = OpenAICompatibleClient(
        api_key=api_key,
        model="test-model",
        base_url="https://llm.test/v1/",
        transport=httpx.MockTransport(server),
        max_retries=max_retries,
        sleep=sleeps.append,
    )
    return client, sleeps


def test_chat_sends_model_tools_and_key_and_parses_tool_calls():
    call = {"id": "c1", "type": "function", "function": {"name": "search_products", "arguments": '{"query":"volet"}'}}
    server = FakeServer([httpx.Response(200, json=_completion(content=None, tool_calls=[call]))])
    client, _ = _client(server)

    reply = client.chat([{"role": "user", "content": "volet ?"}], [{"type": "function"}])

    request = server.requests[0]
    assert request.url == "https://llm.test/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {API_KEY}"
    body = json.loads(request.content)
    assert body["model"] == "test-model"
    assert body["temperature"] == 0
    assert body["tools"] == [{"type": "function"}]
    assert reply.tool_calls[0].name == "search_products"
    assert reply.tool_calls[0].arguments == '{"query":"volet"}'
    assert reply.tokens == 42


def test_chat_without_tools_sends_no_tool_choice():
    server = FakeServer([httpx.Response(200, json=_completion())])
    client, _ = _client(server)

    client.chat([{"role": "user", "content": "x"}], [])

    assert "tool_choice" not in json.loads(server.requests[0].content)


def test_rate_limited_request_is_retried_after_retry_after():
    server = FakeServer(
        [httpx.Response(429, headers={"retry-after": "2"}), httpx.Response(200, json=_completion("ok"))]
    )
    client, sleeps = _client(server)

    reply = client.chat([], [])

    assert reply.content == "ok"
    assert sleeps == [2.0]


def test_retry_wait_is_capped():
    server = FakeServer(
        [httpx.Response(429, headers={"retry-after": "3600"}), httpx.Response(200, json=_completion())]
    )
    client, sleeps = _client(server)

    client.chat([], [])

    assert sleeps == [MAX_RETRY_WAIT_SECONDS]


def test_timeout_is_retried_with_backoff():
    server = FakeServer([httpx.ReadTimeout("slow"), httpx.Response(200, json=_completion("ok"))])
    client, sleeps = _client(server)

    assert client.chat([], []).content == "ok"
    assert sleeps == [1.0]


def test_server_errors_give_up_after_max_retries():
    server = FakeServer([httpx.Response(503) for _ in range(4)])
    client, sleeps = _client(server, max_retries=3)

    with pytest.raises(LLMError):
        client.chat([], [])

    assert len(server.requests) == 4
    assert sleeps == [1.0, 2.0, 4.0]


def test_malformed_tool_call_generation_is_retried():
    server = FakeServer(
        [
            httpx.Response(400, json={"error": {"code": "tool_use_failed", "message": "bad call"}}),
            httpx.Response(200, json=_completion("ok")),
        ]
    )
    client, sleeps = _client(server)

    assert client.chat([], []).content == "ok"
    assert len(server.requests) == 2


def test_client_error_is_not_retried_and_does_not_leak_the_key():
    server = FakeServer([httpx.Response(401, json={"error": {"code": "invalid_api_key", "message": API_KEY}})])
    client, sleeps = _client(server)

    with pytest.raises(LLMError) as raised:
        client.chat([], [])

    assert len(server.requests) == 1
    assert sleeps == []
    assert "invalid_api_key" in str(raised.value)
    assert API_KEY not in str(raised.value)


@pytest.mark.parametrize("api_key", [None, ""])
def test_missing_api_key_fails_without_network_call(api_key):
    server = FakeServer([])
    client, _ = _client(server, api_key=api_key)

    with pytest.raises(LLMError):
        client.chat([], [])

    assert server.requests == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"choices": []},
        {"choices": [{"message": {"content": 12}}]},
        {"choices": [{"message": {"content": None, "tool_calls": [{"id": "c1", "function": {"name": "x"}}]}}]},
        {"choices": [{"message": {"content": "ok"}}], "usage": {"total_tokens": "many"}},
    ],
)
def test_parse_reply_rejects_invalid_structure(payload):
    with pytest.raises(LLMError):
        parse_reply(payload)


def test_non_json_body_is_an_llm_error():
    server = FakeServer([httpx.Response(200, text="<html>")])
    client, _ = _client(server)

    with pytest.raises(LLMError):
        client.chat([], [])
