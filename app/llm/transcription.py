"""Speech to text through an OpenAI-compatible /audio/transcriptions endpoint (Groq Whisper)."""

import logging
import time
from collections.abc import Callable
from typing import Protocol

import httpx

from app.llm.client import MAX_RETRY_WAIT_SECONDS, RETRYABLE_STATUS

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 60.0
MAX_RETRIES = 2
# Formats MediaRecorder produces in Chrome, Edge, Firefox and Safari, with the extension Whisper expects.
AUDIO_EXTENSIONS = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "mp4",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
}


class TranscriptionError(Exception):
    """The speech-to-text service gave no usable text."""


class Transcriber(Protocol):
    def transcribe(self, audio: bytes, content_type: str) -> str: ...


def base_content_type(header: str | None) -> str:
    """'audio/webm;codecs=opus' -> 'audio/webm'."""
    return (header or "").split(";")[0].strip().lower()


class WhisperClient:
    def __init__(
        self,
        api_key: str | None,
        model: str,
        base_url: str,
        timeout: float = TIMEOUT_SECONDS,
        max_retries: int = MAX_RETRIES,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.model = model
        self._api_key = api_key
        self._max_retries = max_retries
        self._sleep = sleep
        self._http = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, transport=transport)

    def transcribe(self, audio: bytes, content_type: str) -> str:
        if not self._api_key:
            raise TranscriptionError("Clé d'API absente (GROQ_API_KEY)")
        extension = AUDIO_EXTENSIONS.get(base_content_type(content_type))
        if extension is None:
            raise TranscriptionError(f"Format audio non pris en charge : {content_type}")
        files = {"file": (f"dictee.{extension}", audio, base_content_type(content_type))}
        data = {"model": self.model, "language": "fr", "response_format": "json", "temperature": "0"}
        headers = {"Authorization": f"Bearer {self._api_key}"}

        for attempt in range(self._max_retries + 1):
            response = None
            try:
                response = self._http.post("/audio/transcriptions", files=files, data=data, headers=headers)
            except httpx.TimeoutException:
                logger.warning("Transcription timeout (attempt %d)", attempt + 1)
            except httpx.TransportError as exc:
                logger.warning("Transcription transport error (attempt %d): %s", attempt + 1, type(exc).__name__)
            else:
                if response.status_code < 400:
                    return _text(response)
                if response.status_code not in RETRYABLE_STATUS:
                    raise TranscriptionError(f"Erreur de transcription : HTTP {response.status_code}")
                logger.warning("Transcription HTTP %d (attempt %d)", response.status_code, attempt + 1)
            if attempt < self._max_retries:
                self._sleep(min(2.0**attempt, MAX_RETRY_WAIT_SECONDS))
        raise TranscriptionError("Transcription indisponible après plusieurs tentatives")


def _text(response: httpx.Response) -> str:
    try:
        text = response.json()["text"]
    except (ValueError, KeyError, TypeError) as exc:
        raise TranscriptionError("Réponse de transcription illisible") from exc
    if not isinstance(text, str):
        raise TranscriptionError("Réponse de transcription illisible")
    return text.strip()
