import httpx
from typing import Tuple

from config import GROQ_API_KEY, GROQ_STT_MODEL

# Whisper occasionally hallucinates these phrases on near-silent clips
HALLUCINATION_PHRASES = {
    "thank you",
    "thank you.",
    "thanks for watching",
    "thanks for watching.",
    "you",
    "bye",
    "bye.",
    "subtitles by",
    "amara.org",
    "mbc",
}


class STTError(Exception):
    pass


_stt_client: httpx.AsyncClient | None = None


def _get_stt_client() -> httpx.AsyncClient:
    global _stt_client
    if _stt_client is None or _stt_client.is_closed:
        _stt_client = httpx.AsyncClient(timeout=20.0)
    return _stt_client


async def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "utterance.wav",
    mime_type: str = "audio/wav",
    language_hint: str = "Auto-detect",
) -> Tuple[str, str]:
    """
    Transcribes customer speech using Groq Whisper.
    Returns (transcript_text, detected_language).
    """
    if not GROQ_API_KEY:
        raise STTError("GROQ_API_KEY is not configured. Add it to your .env file to enable voice transcription.")

    if not audio_bytes or len(audio_bytes) < 1000:
        return "", "unknown"

    data = {
        "model": GROQ_STT_MODEL,
        "response_format": "verbose_json",
        "temperature": "0.0",
        "prompt": "Aura Skincare customer support call in English, Hindi, Hinglish, or Marathi. Order IDs like ORD-101, ORD-102, ORD-103, ORD-104, ORD-105, ORD-106.",
    }
    if language_hint == "English":
        data["language"] = "en"
    elif language_hint == "Hindi":
        data["language"] = "hi"
    elif language_hint == "Marathi":
        data["language"] = "mr"
    # For Auto-detect and Hinglish, let Whisper auto-detect freely

    try:
        client = _get_stt_client()
        resp = await client.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            data=data,
            files={"file": (filename, audio_bytes, mime_type)},
        )
    except httpx.TimeoutException:
        raise STTError("Speech-to-text timed out. Please try speaking again.")
    except httpx.RequestError as exc:
        raise STTError(f"Could not reach speech-to-text provider: {exc}")

    if resp.status_code == 401:
        raise STTError("Invalid GROQ_API_KEY. Please check your API key in .env.")
    if resp.status_code == 429:
        raise STTError("Groq rate limit reached. Please wait a moment and try again.")
    if resp.status_code >= 400:
        raise STTError(f"Speech-to-text error ({resp.status_code}): {resp.text[:200]}")

    payload = resp.json()
    text = (payload.get("text") or "").strip()
    detected_lang = (payload.get("language") or "unknown").strip().lower()

    if text.lower().strip(" .,!?") in HALLUCINATION_PHRASES:
        return "", detected_lang

    return text, detected_lang
