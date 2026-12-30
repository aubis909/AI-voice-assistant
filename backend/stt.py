import re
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


ALLOWED_WHISPER_LANGS = {
    "english", "en",
    "hindi", "hi",
    "marathi", "mr",
    "unknown", "",
}
ARABIC_URDU_RE = re.compile(r"[\u0600-\u06FF]")


async def _call_whisper(
    audio_bytes: bytes,
    filename: str,
    mime_type: str,
    language_code: str | None = None,
) -> Tuple[str, str]:
    data = {
        "model": GROQ_STT_MODEL,
        "response_format": "verbose_json",
        "temperature": "0.0",
        "prompt": "Aura Skincare, ORD-101, ORD-102, ORD-103, ORD-104, ORD-105, ORD-106.",
    }
    if language_code:
        data["language"] = language_code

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

    # Drop pure background noise / non-speech segments before they waste LLM tokens or clutter chat
    segments = payload.get("segments") or []
    if segments and all(float(s.get("no_speech_prob", 0.0)) > 0.72 for s in segments):
        return "", detected_lang

    # Drop accidental Whisper prompt echoes on noisy/silent clips
    low_clean = text.lower().strip(" .,!?")
    if (
        low_clean in HALLUCINATION_PHRASES
        or low_clean.startswith("aura skincare, ord-101")
        or "customers speak order ids" in low_clean
    ):
        return "", detected_lang

    return text, detected_lang


async def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "utterance.wav",
    mime_type: str = "audio/wav",
    language_hint: str = "Auto-detect",
) -> Tuple[str, str]:
    """
    Transcribes customer speech using Groq Whisper (`whisper-large-v3`).
    Includes a foreign-language hallucination guard: if Auto-detect misclassifies
    Indian code-switched speech as an unsupported language (e.g. Icelandic/German),
    retries constrained to English/Hindi so digits and words stay accurate.
    Returns (transcript_text, detected_language).
    """
    if not GROQ_API_KEY:
        raise STTError("GROQ_API_KEY is not configured. Add it to your .env file to enable voice transcription.")

    if not audio_bytes or len(audio_bytes) < 1000:
        return "", "unknown"

    lang_code = None
    if language_hint == "English":
        lang_code = "en"
    elif language_hint == "Hindi":
        lang_code = "hi"
    elif language_hint == "Marathi":
        lang_code = "mr"

    text, detected_lang = await _call_whisper(audio_bytes, filename, mime_type, lang_code)

    # Spoken Hindi is often misclassified by Whisper as Urdu (Arabic script); re-run as Hindi (Devanagari).
    # Other unsupported foreign languages (Icelandic, German, etc.) retry as English.
    if lang_code is None and (detected_lang in ("urdu", "ur") or ARABIC_URDU_RE.search(text)):
        print(
            f"[STT] Whisper returned Urdu/Arabic script ('{detected_lang}'); retrying with language='hi'...",
            flush=True,
        )
        text, detected_lang = await _call_whisper(audio_bytes, filename, mime_type, "hi")
    elif lang_code is None and detected_lang not in ALLOWED_WHISPER_LANGS:
        print(
            f"[STT] Whisper detected unsupported language '{detected_lang}'; retrying with language='en'...",
            flush=True,
        )
        text, detected_lang = await _call_whisper(audio_bytes, filename, mime_type, "en")

    if text.lower().strip(" .,!?") in HALLUCINATION_PHRASES:
        return "", detected_lang

    return text, detected_lang
