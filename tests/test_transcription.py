"""Dictation through Whisper: client with a mocked transport, route with a fake transcriber."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.llm.transcription import TranscriptionError, WhisperClient, base_content_type
from app.main import api, app
from app.rate_limit import RateLimiter
from app.routers.auth import require_session
from app.routers.transcription import MAX_AUDIO_BYTES, get_transcriber, get_transcription_limiter

client = TestClient(app)
AUDIO = b"fake-opus-bytes"


def _whisper(handler, sleeps=None):
    return WhisperClient(
        api_key="test-key", model="whisper-test", base_url="https://stt.test/v1",
        transport=httpx.MockTransport(handler), sleep=(sleeps.append if sleeps is not None else lambda _: None),
    )


# ---------- Client ----------


def test_transcribe_sends_audio_model_and_french_and_returns_clean_text():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = request.content
        return httpx.Response(200, json={"text": "  2 fenêtres PVC, dépose totale  "})

    text = _whisper(handler).transcribe(AUDIO, "audio/webm;codecs=opus")

    assert text == "2 fenêtres PVC, dépose totale"
    assert seen["url"] == "https://stt.test/v1/audio/transcriptions"
    assert seen["auth"] == "Bearer test-key"
    assert b'filename="dictee.webm"' in seen["body"]
    assert b"whisper-test" in seen["body"]
    assert b'name="language"\r\n\r\nfr' in seen["body"]
    assert AUDIO in seen["body"]


def test_transcribe_without_api_key_fails_without_calling():
    calls = []
    whisper = WhisperClient(api_key=None, model="m", base_url="https://stt.test/v1",
                            transport=httpx.MockTransport(lambda r: calls.append(r)))

    with pytest.raises(TranscriptionError):
        whisper.transcribe(AUDIO, "audio/webm")
    assert calls == []


def test_transcribe_rejects_unknown_audio_format():
    with pytest.raises(TranscriptionError):
        _whisper(lambda r: httpx.Response(200, json={"text": "x"})).transcribe(AUDIO, "video/mp4")


def test_client_error_is_not_retried():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(400, json={"error": {"message": "bad"}})

    with pytest.raises(TranscriptionError):
        _whisper(handler).transcribe(AUDIO, "audio/ogg")
    assert len(calls) == 1


def test_server_error_is_retried_then_succeeds():
    responses = [httpx.Response(503), httpx.Response(200, json={"text": "ok"})]
    sleeps = []

    text = _whisper(lambda r: responses.pop(0), sleeps).transcribe(AUDIO, "audio/mp4")

    assert text == "ok"
    assert sleeps == [1.0]


def test_repeated_failures_raise_after_bounded_retries():
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ConnectError("down")

    with pytest.raises(TranscriptionError):
        _whisper(handler).transcribe(AUDIO, "audio/wav")
    assert len(calls) == 3


@pytest.mark.parametrize("payload", [{"other": 1}, {"text": 12}])
def test_unreadable_reply_raises(payload):
    with pytest.raises(TranscriptionError):
        _whisper(lambda r: httpx.Response(200, json=payload)).transcribe(AUDIO, "audio/webm")


@pytest.mark.parametrize(
    ("header", "expected"),
    [("audio/webm;codecs=opus", "audio/webm"), (" Audio/OGG ", "audio/ogg"), ("", ""), (None, "")],
)
def test_base_content_type(header, expected):
    assert base_content_type(header) == expected


# ---------- Route ----------


class FakeTranscriber:
    def __init__(self, text="note dictée", error=None):
        self.text, self.error, self.calls = text, error, []

    def transcribe(self, audio, content_type):
        self.calls.append((audio, content_type))
        if self.error:
            raise self.error
        return self.text


@pytest.fixture
def fake():
    transcriber = FakeTranscriber()
    api.dependency_overrides[get_transcriber] = lambda: transcriber
    api.dependency_overrides[get_transcription_limiter] = lambda: RateLimiter(100)
    yield transcriber
    api.dependency_overrides.pop(get_transcriber, None)
    api.dependency_overrides.pop(get_transcription_limiter, None)


def _post(body=AUDIO, content_type="audio/webm;codecs=opus"):
    return client.post("/api/transcription", content=body, headers={"Content-Type": content_type})


def test_route_returns_the_text(fake):
    response = _post()

    assert response.status_code == 200
    assert response.json() == {"text": "note dictée"}
    assert fake.calls == [(AUDIO, "audio/webm;codecs=opus")]


def test_route_rejects_non_audio_content(fake):
    response = _post(content_type="application/json")

    assert response.status_code == 415
    assert fake.calls == []


def test_route_rejects_empty_recording(fake):
    response = _post(body=b"")

    assert response.status_code == 422
    assert fake.calls == []


def test_route_rejects_too_long_recording(fake):
    response = _post(body=b"0" * (MAX_AUDIO_BYTES + 1))

    assert response.status_code == 413
    assert fake.calls == []


def test_route_turns_service_failure_into_503(fake):
    fake.error = TranscriptionError("down")

    response = _post()

    assert response.status_code == 503
    assert response.json()["detail"] == "Transcription indisponible."


def test_route_limits_dictations_per_client(fake):
    limiter = RateLimiter(1)
    api.dependency_overrides[get_transcription_limiter] = lambda: limiter

    assert _post().status_code == 200
    response = _post()

    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"


def test_route_requires_a_session(fake):
    api.dependency_overrides.pop(require_session)

    assert _post().status_code == 401
    assert fake.calls == []
