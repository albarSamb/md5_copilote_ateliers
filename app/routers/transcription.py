"""POST /api/transcription: Bruno's dictated site note, turned into text by Whisper."""

import logging
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request, status
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.llm.transcription import AUDIO_EXTENSIONS, Transcriber, TranscriptionError, WhisperClient, base_content_type
from app.rate_limit import RateLimiter
from app.routers.ask import RATE_LIMIT_WINDOW_SECONDS, client_key
from app.schemas import TranscriptionOut

logger = logging.getLogger(__name__)

router = APIRouter(tags=["dictée"])

# About 5 minutes of speech in webm/opus; a site note is much shorter.
MAX_AUDIO_BYTES = 5 * 1024 * 1024


@lru_cache
def get_transcriber() -> Transcriber:
    settings = get_settings()
    return WhisperClient(api_key=settings.groq_api_key, model=settings.stt_model, base_url=settings.llm_base_url)


@lru_cache
def get_transcription_limiter() -> RateLimiter:
    return RateLimiter(get_settings().transcription_limit_per_client, RATE_LIMIT_WINDOW_SECONDS)


async def _read_audio(request: Request) -> bytes:
    """Read the body, stopping as soon as it exceeds the limit."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_AUDIO_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail="Enregistrement trop long (5 Mo au plus).")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_AUDIO_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail="Enregistrement trop long (5 Mo au plus).")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/transcription", response_model=TranscriptionOut)
async def transcription(
    request: Request,
    transcriber: Transcriber = Depends(get_transcriber),
    limiter: RateLimiter = Depends(get_transcription_limiter),
) -> TranscriptionOut:
    """Raw audio body (Content-Type audio/webm, audio/ogg, audio/mp4, audio/mpeg or audio/wav)."""
    content_type = request.headers.get("content-type", "")
    if base_content_type(content_type) not in AUDIO_EXTENSIONS:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Format audio non pris en charge.")
    if not limiter.allow(client_key(request)):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de dictées : réessayez dans une minute.",
            headers={"Retry-After": str(RATE_LIMIT_WINDOW_SECONDS)},
        )
    audio = await _read_audio(request)
    if not audio:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Enregistrement vide.")
    try:
        text = await run_in_threadpool(transcriber.transcribe, audio, content_type)
    except TranscriptionError as exc:
        logger.warning("Transcription failure: %s", exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Transcription indisponible.")
    return TranscriptionOut(text=text)
