"""Chat-completion client for an OpenAI-compatible API (Groq by default)."""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import httpx

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_RETRIES = 3
MAX_RETRY_WAIT_SECONDS = 20.0
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
RETRYABLE_ERROR_CODES = {"tool_use_failed"}


class LLMError(Exception):
    """The LLM could not give a usable answer (unavailable, misconfigured, invalid reply)."""


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class LLMReply:
    content: str | None
    tool_calls: tuple[ToolCall, ...]
    tokens: int


class LLMClient(Protocol):
    model: str

    def chat(self, messages: list[dict], tools: list[dict]) -> LLMReply: ...


def parse_reply(payload: object) -> LLMReply:
    """Validate the structure of a chat-completion response."""
    try:
        message = payload["choices"][0]["message"]
        content = message.get("content")
        if content is not None and not isinstance(content, str):
            raise TypeError("content")
        calls = []
        for call in message.get("tool_calls") or []:
            function = call["function"]
            if not all(isinstance(v, str) for v in (call["id"], function["name"], function["arguments"])):
                raise TypeError("tool call")
            calls.append(ToolCall(id=call["id"], name=function["name"], arguments=function["arguments"]))
        tokens = (payload.get("usage") or {}).get("total_tokens") or 0
        if not isinstance(tokens, int):
            raise TypeError("usage")
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise LLMError(f"Réponse du LLM invalide ({exc})") from exc
    return LLMReply(content=content, tool_calls=tuple(calls), tokens=tokens)


class OpenAICompatibleClient:
    def __init__(
        self,
        api_key: str | None,
        model: str,
        base_url: str,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.model = model
        self._api_key = api_key
        self._max_retries = max_retries
        self._sleep = sleep
        self._http = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, transport=transport)

    def _wait_seconds(self, attempt: int, response: httpx.Response | None) -> float:
        retry_after = response.headers.get("retry-after") if response is not None else None
        try:
            wait = float(retry_after) if retry_after else 2.0**attempt
        except ValueError:
            wait = 2.0**attempt
        return min(wait, MAX_RETRY_WAIT_SECONDS)

    def chat(self, messages: list[dict], tools: list[dict]) -> LLMReply:
        if not self._api_key:
            raise LLMError("Clé d'API du LLM absente (GROQ_API_KEY)")
        payload: dict = {"model": self.model, "messages": messages, "temperature": 0}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        headers = {"Authorization": f"Bearer {self._api_key}"}

        for attempt in range(self._max_retries + 1):
            response = None
            try:
                response = self._http.post("/chat/completions", json=payload, headers=headers)
            except httpx.TimeoutException:
                logger.warning("LLM timeout (attempt %d)", attempt + 1)
            except httpx.TransportError as exc:
                logger.warning("LLM transport error (attempt %d): %s", attempt + 1, type(exc).__name__)
            else:
                if response.status_code < 400:
                    try:
                        return parse_reply(response.json())
                    except ValueError as exc:
                        raise LLMError("Réponse du LLM illisible (JSON)") from exc
                code = _error_code(response)
                # tool_use_failed: the model produced a malformed tool call; a new draw usually works.
                if response.status_code not in RETRYABLE_STATUS and code not in RETRYABLE_ERROR_CODES:
                    raise LLMError(f"Erreur du LLM : HTTP {response.status_code} {code}")
                logger.warning("LLM HTTP %d (attempt %d)", response.status_code, attempt + 1)
            if attempt < self._max_retries:
                self._sleep(self._wait_seconds(attempt, response))
        raise LLMError("LLM indisponible après plusieurs tentatives")


def _error_code(response: httpx.Response) -> str:
    # Only the provider's error code, never the full body (it could echo the request).
    try:
        error = response.json().get("error") or {}
        return str(error.get("code") or error.get("type") or "")
    except (ValueError, AttributeError):
        return ""
