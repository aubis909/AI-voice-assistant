import base64
import re
from typing import Tuple

import edge_tts
import httpx

from config import SARVAM_API_KEY, SARVAM_TTS_MODEL, VOICE_MAP, VOICES


class TTSError(Exception):
    pass


DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
HINGLISH_MARKERS = {
    "aap", "aapka", "aapki", "main", "mein", "hoon", "hain", "hai", "kya", "kaise",
    "namaste", "dhanyavaad", "shukriya", "bilkul", "kripya", "chinta", "madad",
    "bata", "dijiye", "kar", "sakti", "sakta", "nahi", "nahin", "ji", "theek",
}


MARATHI_DEVANAGARI_MARKERS = {
    "आहे", "आहेत", "तुमची", "तुमचा", "तुमचे", "तुम्ही", "नमस्कार", "माझा", "माझी",
    "माझे", "कसे", "कशी", "काय", "नाही", "होय", "मदत", "करू", "शकते", "ऑर्डर", "सांगा",
}


def _detect_tts_language(text: str, setting_lang: str) -> str:
    if setting_lang == "Marathi":
        return "mr-IN"
    if setting_lang in ("Hindi", "Hinglish"):
        return "hi-IN"
    if setting_lang == "English":
        return "en-IN"
    if DEVANAGARI_RE.search(text):
        deva_words = set(re.findall(r"[\u0900-\u097F]+", text))
        if len(deva_words & MARATHI_DEVANAGARI_MARKERS) >= 1 and "है" not in deva_words and "हूँ" not in deva_words:
            return "mr-IN"
        return "hi-IN"
    words = set(re.findall(r"[a-zA-Z]+", text.lower()))
    if len(words & HINGLISH_MARKERS) >= 2:
        return "hi-IN"
    return "en-IN"


_sarvam_client: httpx.AsyncClient | None = None


def _get_sarvam_client() -> httpx.AsyncClient:
    global _sarvam_client
    if _sarvam_client is None or _sarvam_client.is_closed:
        _sarvam_client = httpx.AsyncClient(timeout=20.0)
    return _sarvam_client


async def _sarvam_tts(text: str, voice_id: str, speed: float, language: str) -> Tuple[str, str]:
    voice_cfg = VOICE_MAP.get(voice_id, VOICES[0])
    target_lang = _detect_tts_language(text, language)
    pace = round(max(0.5, min(2.0, float(speed))), 2)

    payload = {
        "text": text[:2400],
        "target_language_code": target_lang,
        "speaker": voice_cfg["sarvam_speaker"],
        "pace": pace,
        "speech_sample_rate": 16000,
        "output_audio_codec": "mp3",
        "model": SARVAM_TTS_MODEL,
    }

    client = _get_sarvam_client()
    resp = await client.post(
        "https://api.sarvam.ai/text-to-speech",
        headers={
            "api-subscription-key": SARVAM_API_KEY,
            "Content-Type": "application/json",
        },
        json=payload,
    )

    if resp.status_code >= 400:
        raise TTSError(f"Sarvam TTS error ({resp.status_code}): {resp.text[:200]}")

    data = resp.json()
    audios = data.get("audios") or []
    if not audios:
        raise TTSError("Sarvam TTS returned empty audio.")
    return audios[0], "audio/mpeg"


async def _edge_tts(text: str, voice_id: str, speed: float, language: str) -> Tuple[str, str]:
    voice_cfg = VOICE_MAP.get(voice_id, VOICES[0])
    target_lang = _detect_tts_language(text, language)

    # Convert speed (0.7 - 1.3) to Edge TTS percentage rate ("-30%" to "+30%")
    pct = int(round((float(speed) - 1.0) * 100))
    rate_str = f"{pct:+d}%"

    if target_lang == "mr-IN":
        voice_name = voice_cfg.get("edge_mr", "mr-IN-AarohiNeural")
    elif target_lang == "hi-IN":
        voice_name = voice_cfg["edge_hi"]
    else:
        voice_name = voice_cfg["edge_en"]

    async def _run(vname: str) -> bytes:
        communicate = edge_tts.Communicate(text=text, voice=vname, rate=rate_str)
        chunks = []
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                chunks.append(chunk["data"])
        return b"".join(chunks)

    try:
        audio_bytes = await _run(voice_name)
    except Exception:
        # Fallback voice if expressive voice isn't available
        audio_bytes = await _run(voice_cfg["edge_en_fallback"])

    if not audio_bytes:
        raise TTSError("Edge TTS produced empty audio.")

    return base64.b64encode(audio_bytes).decode("ascii"), "audio/mpeg"


async def synthesize_speech(
    text: str,
    voice_id: str = "aria_warm",
    speed: float = 1.0,
    language: str = "Auto-detect",
) -> Tuple[str, str, str]:
    """
    Synthesizes speech audio.
    Uses Sarvam AI if SARVAM_API_KEY is configured, otherwise falls back cleanly to Microsoft Edge Neural TTS.
    Returns (base64_audio, mime_type, provider_used).
    """
    clean_text = (text or "").strip()
    if not clean_text:
        return "", "audio/mpeg", "none"

    if SARVAM_API_KEY:
        try:
            b64, mime = await _sarvam_tts(clean_text, voice_id, speed, language)
            return b64, mime, "sarvam"
        except Exception as exc:
            # Automatic fallback to Edge TTS so calls never hang if Sarvam credits run out
            print(f"[TTS] Sarvam failed, falling back to Edge TTS: {exc}", flush=True)

    try:
        b64, mime = await _edge_tts(clean_text, voice_id, speed, language)
        return b64, mime, "edge-tts"
    except Exception as exc:
        raise TTSError(f"Text-to-speech failed: {exc}")
