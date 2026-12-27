"""Multilingual Voice Command endpoints (STT: Sarvam AI only; TTS: gTTS).

Security & Architecture:
- Authenticated via get_current_user (same Bearer/session auth as REST & MCP).
- Transcription NEVER executes orders or tools directly; it returns text for the
  user to review/edit before sending to the existing /api/chat LangGraph agent.
- Uses existing 8 MCP tools indirectly through /api/chat (no duplicate voice tools).
"""

from __future__ import annotations

import io
import os
import re

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.models import User
from app.security import get_current_user

router = APIRouter(prefix="/api/voice", tags=["voice"])

MAX_AUDIO_BYTES = 12 * 1024 * 1024  # 12 MB safety cap

GTTS_LANG_MAP: dict[str, str] = {
    "en": "en",
    "hi": "hi",
    "hinglish": "hi",
    "kn": "kn",
    "ta": "ta",
    "te": "te",
    "ml": "ml",
    "bn": "bn",
    "mr": "mr",
    "gu": "gu",
    "pa": "pa",
}

SARVAM_LANG_NORMALIZE: dict[str, str] = {
    "en-in": "en",
    "hi-in": "hi",
    "kn-in": "kn",
    "ta-in": "ta",
    "te-in": "te",
    "ml-in": "ml",
    "bn-in": "bn",
    "mr-in": "mr",
    "gu-in": "gu",
    "pa-in": "pa",
}


class TranscribeResponse(BaseModel):
    text: str
    language: str = "en"
    provider: str = "sarvam"


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1200)
    language: str = Field(default="en", max_length=20)


@router.post("/transcribe", response_model=TranscribeResponse)
async def transcribe_audio(
    audio: UploadFile = File(...),
    _current_user: User = Depends(get_current_user),
) -> TranscribeResponse:
    """Transcribe multilingual Indian-language audio using Sarvam AI (saarika:v2)."""
    data = await audio.read()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Empty audio recording. Please try speaking again.",
        )
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Audio recording is too large (max 12 MB).",
        )

    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SARVAM_API_KEY is not configured in .env.",
        )

    model_name = os.getenv("SARVAM_STT_MODEL", "saaras:v3").strip() or "saaras:v3"
    if model_name == "saarika:v2":
        model_name = "saaras:v3"
    # mode="translit" returns Hindi/Indian speech in Roman script ("Mere cart mein do paneer tikka add kar do.")
    stt_mode = os.getenv("SARVAM_STT_MODE", "translit").strip() or "translit"
    mime_type = (audio.content_type or "audio/webm").split(";")[0].strip() or "audio/webm"
    filename = audio.filename or "voice.webm"

    try:
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(
                "https://api.sarvam.ai/speech-to-text",
                headers={"api-subscription-key": api_key},
                files={"file": (filename, data, mime_type)},
                data={
                    "model": model_name,
                    "language_code": "unknown",
                    "mode": stt_mode,
                },
            )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Sarvam AI connection failed: {exc}",
        ) from exc

    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Sarvam AI STT error (HTTP {resp.status_code}): {resp.text[:240]}",
        )

    body = resp.json()
    text = str(body.get("transcript") or body.get("text") or "").strip()
    raw_lang = str(body.get("language_code") or "en-IN").strip().lower()
    lang = SARVAM_LANG_NORMALIZE.get(raw_lang, raw_lang.split("-")[0] or "en")
    return TranscribeResponse(text=text, language=lang, provider="sarvam")


@router.post("/speak")
def speak_text(
    payload: SpeakRequest,
    _current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """Synthesize natural multilingual MP3 audio via gTTS."""
    clean = re.sub(r"[*_`#•]+", " ", payload.text)
    clean = re.sub(r"\s+", " ", clean).strip()[:800]
    if not clean:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No text provided for speech synthesis.",
        )

    lang_key = payload.language.strip().lower()
    gtts_lang = GTTS_LANG_MAP.get(lang_key, "en")
    tld = "co.in" if gtts_lang == "en" else "com"

    try:
        from gtts import gTTS

        buf = io.BytesIO()
        tts = gTTS(text=clean, lang=gtts_lang, tld=tld)
        tts.write_to_fp(buf)
        buf.seek(0)
        return StreamingResponse(buf, media_type="audio/mpeg")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Speech synthesis failed: {exc}",
        ) from exc
