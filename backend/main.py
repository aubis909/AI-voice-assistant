import asyncio
import base64
import json
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config import GROQ_API_KEY, SARVAM_API_KEY, VOICES, VOICE_MAP
from database import (
    get_call,
    get_voice_settings,
    init_db,
    list_calls,
    list_orders,
    list_products,
    next_call_id,
    reset_demo_orders,
    reset_voice_settings,
    save_call,
    save_voice_settings,
)
from llm import LLMError, generate_call_record, run_agent_turn
from stt import STTError, transcribe_audio
from tts import TTSError, synthesize_speech

init_db()

app = FastAPI(title="Aura Skincare — Aria AI Voice Agent", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class VoiceSettingsPayload(BaseModel):
    speed: float = 1.0
    tone: str = "Friendly"
    voice: str = "aria_warm"
    language: str = "Auto-detect"
    reply_length: str = "Short"
    custom_instructions: str = ""


class VoicePreviewPayload(BaseModel):
    voice_id: str
    speed: float = 1.0


def _infer_turn_language(user_text: str, whisper_lang: str) -> str:
    txt = (user_text or "").strip()
    low = txt.lower()
    if re.search(r"\bmarathi\b", low) or "मराठी" in txt:
        return "Marathi"
    if re.search(r"[\u0900-\u097F]", txt):
        deva_words = set(re.findall(r"[\u0900-\u097F]+", txt))
        marathi_deva = {
            "आहे", "आहेत", "तुमची", "तुमचा", "तुम्ही", "नमस्कार", "माझा", "माझी",
            "माझे", "कसे", "कशी", "काय", "नाही", "होय", "मदत", "सांगा", "कुठे", "कधी",
        }
        if (deva_words & marathi_deva) and "है" not in deva_words and "हूँ" not in deva_words:
            return "Marathi"
        if whisper_lang in ("mr", "marathi"):
            return "Marathi"
        return "Hindi"
    if "hinglish" in low:
        return "Hinglish"
    if re.search(r"\bhindi\b", low) and not re.search(r"\benglish\b", low):
        return "Hindi"
    if re.search(r"\benglish\b", low) and not re.search(r"\bhindi\b", low):
        return "English"
    marathi_roman = {
        "maza", "mazha", "majha", "majhi", "tumhi", "tumcha", "aahe", "ahe", "nahi",
        "kasa", "kashi", "kay", "kuthe", "kadhi", "namaskar", "sanga", "madat", "mala",
        "bhetel", "milel", "milnar", "ka", "ho", "nako",
    }
    hinglish_words = {
        "mera", "meri", "mere", "aap", "aapka", "kya", "kaise", "kab", "karo", "karna",
        "hai", "hain", "hoon", "nahi", "nahin", "batao", "bataiye", "chahiye", "cancel",
        "namaste", "haan", "ji", "bhai", "yaar", "theek", "mujhe", "hum", "tum", "acha", "accha",
    }
    words = set(re.findall(r"[a-zA-Z]+", low))
    if "ma la" in low or len(words & marathi_roman) >= 2:
        return "Marathi"
    if len(words & hinglish_words) >= 2:
        return "Hinglish"
    if whisper_lang in ("mr", "marathi"):
        return "Marathi"
    if whisper_lang in ("hi", "hindi", "ur", "urdu"):
        return "Hindi"
    if whisper_lang in ("en", "english"):
        return "English"
    return ""


def _now_ts() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


def _greeting_for_settings(settings: Dict[str, Any]) -> str:
    lang = settings.get("language", "Auto-detect")
    tone = settings.get("tone", "Friendly")

    if lang == "Hindi":
        if tone == "Formal":
            return "नमस्ते, Aura Skincare सपोर्ट में आपका स्वागत है। मैं आर्या बोल रही हूँ। कृपया बताएं, मैं आपकी क्या सहायता कर सकती हूँ?"
        if tone == "Empathetic":
            return "नमस्ते, मैं आर्या हूँ Aura Skincare से। आप बेझिझक बताइए, आज मैं आपकी किस तरह मदद कर सकती हूँ?"
        return "नमस्ते! मैं आर्या बोल रही हूँ Aura Skincare से। आज मैं आपके ऑर्डर में आपकी क्या मदद कर सकती हूँ?"

    if lang == "Hinglish":
        if tone == "Formal":
            return "Namaste, Aura Skincare support mein aapka swagat hai. Main Aria hoon. Kripya batayein, aaj main aapki kya madad kar sakti hoon?"
        if tone == "Empathetic":
            return "Hi, main Aria hoon Aura Skincare se. Chinta mat kijiye, batayein aaj main aapki kaise madad kar sakti hoon?"
        return "Hi! Main Aria hoon Aura Skincare se. Batayein, aaj main aapki kya help kar sakti hoon?"

    if lang == "Marathi":
        if tone == "Formal":
            return "नमस्कार, Aura Skincare सपोर्टमध्ये तुमचे स्वागत आहे. मी आर्या बोलतेय. कृपया सांगा, आज मी तुमची काय मदत करू शकते?"
        if tone == "Empathetic":
            return "नमस्कार, मी आर्या बोलतेय Aura Skincare मधून. काळजी करू नका, सांगा आज मी तुमची कशी मदत करू शकते?"
        return "नमस्कार! मी आर्या बोलतेय Aura Skincare मधून. आज मी तुमच्या ऑर्डरसाठी काय मदत करू शकते?"

    if lang == "English":
        if tone == "Formal":
            return "Hello, thank you for calling Aura Skincare support. My name is Aria. How may I assist you today?"
        if tone == "Empathetic":
            return "Hi there, I am Aria from Aura Skincare. I am here to help — what can I take care of for you today?"
        return "Hi! I'm Aria from Aura Skincare. How can I help you today?"

    # Auto-detect: invite the caller to choose English, Hindi, Hinglish, or Marathi
    if tone == "Formal":
        return "Hello, thank you for calling Aura Skincare support. My name is Aria. Would you prefer to speak in English, Hindi, Hinglish, or Marathi? How may I assist you today?"
    if tone == "Empathetic":
        return "Hi there, I am Aria from Aura Skincare. Feel free to speak in English, Hindi, Hinglish, or Marathi — whichever you prefer. How can I help you today?"
    return "Hi! I'm Aria from Aura Skincare. Would you prefer to speak in English, Hindi, Hinglish, or Marathi? How can I help you today?"


def _silence_checkin_text(language: str) -> str:
    if language == "Marathi":
        return "हॅलो, तुम्ही अजून लाईनवर आहात का? तुम्हाला ऑर्डरबद्दल काही विचारायचे असल्यास नक्की सांगा."
    if language == "Hindi":
        return "हेलो, क्या आप अभी भी लाइन पर हैं? अगर आपको ऑर्डर के बारे में कुछ पूछना है तो बताइए।"
    if language == "Hinglish":
        return "Hello, kya aap abhi bhi line par hain? Agar aapko koi help chahiye toh zaroor batayein."
    return "Hello, are you still there? Let me know if there is anything I can help you with."


def _silence_goodbye_text(language: str) -> str:
    if language == "Marathi":
        return "बहुतेक तुम्ही सध्या व्यस्त आहात. Aura Skincare ला कॉल केल्याबद्दल धन्यवाद, तुमचा दिवस शुभ असो!"
    if language == "Hindi":
        return "लगता है आप अभी व्यस्त हैं। Aura Skincare को कॉल करने के लिए धन्यवाद, आपका दिन शुभ हो!"
    if language == "Hinglish":
        return "Lagta hai aap abhi busy hain. Aura Skincare ko call karne ke liye thank you, have a lovely day!"
    return "It seems you might have stepped away. Thank you for calling Aura Skincare — have a wonderful day!"


# ---- REST Endpoints ----

@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "groq_configured": bool(GROQ_API_KEY),
        "tts_provider": "sarvam" if SARVAM_API_KEY else "edge-tts",
    }


@app.get("/api/orders")
async def api_list_orders():
    return {"orders": list_orders()}


@app.get("/api/products")
async def api_list_products():
    return {"products": list_products()}


@app.post("/api/orders/reset")
async def api_reset_orders():
    return {"orders": reset_demo_orders()}


@app.get("/api/settings")
async def api_get_settings():
    return {"settings": get_voice_settings()}


@app.put("/api/settings")
async def api_save_settings(payload: VoiceSettingsPayload):
    saved = save_voice_settings(payload.model_dump())
    return {"settings": saved}


@app.post("/api/settings/reset")
async def api_reset_settings():
    saved = reset_voice_settings()
    return {"settings": saved}


@app.get("/api/voices")
async def api_list_voices():
    return {"voices": VOICES}


@app.post("/api/voices/preview")
async def api_preview_voice(payload: VoicePreviewPayload):
    voice_cfg = VOICE_MAP.get(payload.voice_id)
    if not voice_cfg:
        raise HTTPException(status_code=404, detail="Voice not found")
    try:
        audio_b64, mime_type, provider = await synthesize_speech(
            text=voice_cfg["preview_text"],
            voice_id=payload.voice_id,
            speed=payload.speed,
            language="Auto-detect",
        )
        return {
            "audio_base64": audio_b64,
            "mime_type": mime_type,
            "provider": provider,
            "text": voice_cfg["preview_text"],
        }
    except TTSError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/api/calls")
async def api_list_calls():
    return {"calls": list_calls()}


@app.get("/api/calls/{call_id}")
async def api_get_call(call_id: str):
    call = get_call(call_id)
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")
    return {"call": call}


@app.get("/api/dashboard")
async def api_dashboard():
    calls = list_calls()
    total = len(calls)
    resolved = 0
    escalated = 0
    unresolved = 0
    latencies: List[float] = []
    intents = Counter()
    languages = Counter()
    sentiments = Counter()
    follow_ups: List[Dict[str, Any]] = []

    for c in calls:
        rec = c.get("record") or {}
        status = rec.get("resolution_status", "RESOLVED")
        if status == "RESOLVED":
            resolved += 1
        elif status == "ESCALATED":
            escalated += 1
        else:
            unresolved += 1

        if c.get("avg_latency_ms") is not None:
            latencies.append(float(c["avg_latency_ms"]))

        intents[rec.get("customer_intent", "GENERAL_INQUIRY")] += 1
        languages[rec.get("language", "English")] += 1
        sentiments[rec.get("customer_sentiment", "NEUTRAL")] += 1

        needs_followup = (
            rec.get("handed_off_to_human")
            or status in ("ESCALATED", "UNRESOLVED", "DROPPED")
            or rec.get("customer_sentiment") in ("FRUSTRATED", "NEGATIVE")
        )
        if needs_followup:
            follow_ups.append(
                {
                    "call_id": c["call_id"],
                    "started_at": c["started_at"],
                    "customer_intent": rec.get("customer_intent", "GENERAL_INQUIRY"),
                    "order_id": rec.get("order_id"),
                    "resolution_status": status,
                    "customer_sentiment": rec.get("customer_sentiment", "NEUTRAL"),
                    "handed_off_to_human": bool(rec.get("handed_off_to_human", False)),
                    "call_summary": rec.get("call_summary", ""),
                }
            )

    avg_latency = round(sum(latencies) / len(latencies)) if latencies else 0
    resolution_rate = round((resolved / total) * 100, 1) if total else 0.0
    handoff_rate = round((escalated / total) * 100, 1) if total else 0.0

    return {
        "total_calls": total,
        "resolved_calls": resolved,
        "escalated_calls": escalated,
        "unresolved_calls": unresolved,
        "resolution_rate": resolution_rate,
        "handoff_rate": handoff_rate,
        "avg_latency_ms": avg_latency,
        "top_intents": [{"intent": k, "count": v} for k, v in intents.most_common(6)],
        "languages": [{"language": k, "count": v} for k, v in languages.most_common()],
        "sentiments": [{"sentiment": k, "count": v} for k, v in sentiments.most_common()],
        "follow_up_calls": follow_ups,
    }


# ---- Real-Time Voice WebSocket ----

@app.websocket("/ws/call")
async def call_websocket(ws: WebSocket):
    await ws.accept()

    call_id = next_call_id()
    started_at = datetime.now(timezone.utc).isoformat()
    start_monotonic = time.monotonic()

    voice_settings = get_voice_settings()
    conversation_messages: List[Dict[str, Any]] = []
    transcript: List[Dict[str, Any]] = []
    latencies_ms: List[float] = []
    session_state: Dict[str, Any] = {
        "call_id": call_id,
        "customer_verified": False,
        "verified_order_id": None,
        "verified_phone_last4": None,
        "customer_name": None,
        "handed_off_to_human": False,
        "handoff": None,
        "tool_events": [],
        "detected_language_label": "English" if voice_settings.get("language") == "Auto-detect" else voice_settings.get("language"),
        "silence_strikes": 0,
    }

    active_turn_task: Optional[asyncio.Task] = None
    call_finalized = False

    async def safe_send(payload: Dict[str, Any]) -> None:
        try:
            await ws.send_json(payload)
        except Exception:
            pass

    async def finalize_call(send_response: bool = True) -> None:
        nonlocal call_finalized
        if call_finalized:
            return
        call_finalized = True

        if active_turn_task and not active_turn_task.done():
            active_turn_task.cancel()

        ended_at = datetime.now(timezone.utc).isoformat()
        duration_sec = max(0.5, time.monotonic() - start_monotonic)
        avg_latency = (sum(latencies_ms) / len(latencies_ms)) if latencies_ms else None

        # Only persist calls that actually started / had transcript
        if transcript:
            record = await generate_call_record(
                transcript=transcript,
                tool_events=session_state["tool_events"],
                voice_settings=voice_settings,
                session_state=session_state,
            )
            saved = save_call(
                call_id=call_id,
                started_at=started_at,
                ended_at=ended_at,
                duration_sec=duration_sec,
                avg_latency_ms=avg_latency,
                transcript=transcript,
                tool_events=session_state["tool_events"],
                record=record,
                handoff=session_state.get("handoff"),
            )
            if send_response:
                await safe_send({"type": "call_ended", "call": saved})
        else:
            if send_response:
                await safe_send({"type": "call_ended", "call": None})

    async def process_customer_turn(
        user_text: str,
        turn_start: float,
        detected_lang: str = "unknown",
    ) -> None:
        try:
            session_state["silence_strikes"] = 0
            inferred_lang = _infer_turn_language(user_text, detected_lang)
            if voice_settings.get("language") in ("English", "Hindi", "Hinglish", "Marathi"):
                session_state["detected_language_label"] = voice_settings["language"]
                turn_lang_hint = voice_settings["language"]
            else:
                turn_lang_hint = inferred_lang or session_state.get("detected_language_label", "English")
                if inferred_lang:
                    session_state["detected_language_label"] = inferred_lang

            user_entry = {
                "role": "customer",
                "text": user_text,
                "timestamp": _now_ts(),
            }
            transcript.append(user_entry)
            conversation_messages.append({"role": "user", "content": user_text})
            await safe_send({"type": "transcript", "entry": user_entry})
            await safe_send({"type": "status", "status": "thinking"})

            async def _emit_tool(event: Dict[str, Any]):
                await safe_send({"type": "tool_event", "event": event})

            reply_text, side_effects = await run_agent_turn(
                conversation_messages=conversation_messages,
                voice_settings=voice_settings,
                session_state=session_state,
                on_tool_event=_emit_tool,
                turn_language_hint=turn_lang_hint,
            )

            if side_effects.get("orders_updated"):
                await safe_send({"type": "orders_updated", "orders": list_orders()})

            if side_effects.get("handoff"):
                await safe_send({"type": "handoff", "handoff": side_effects["handoff"]})

            tts_lang = (
                voice_settings.get("language", "Auto-detect")
                if voice_settings.get("language") in ("English", "Hindi", "Hinglish", "Marathi")
                else turn_lang_hint
            )
            audio_b64, mime_type, tts_provider = await synthesize_speech(
                text=reply_text,
                voice_id=voice_settings.get("voice", "aria_warm"),
                speed=float(voice_settings.get("speed", 1.0)),
                language=tts_lang,
            )

            latency_ms = round((time.monotonic() - turn_start) * 1000)
            latencies_ms.append(latency_ms)

            aria_entry = {
                "role": "aria",
                "text": reply_text,
                "timestamp": _now_ts(),
                "latency_ms": latency_ms,
                "tts_provider": tts_provider,
            }
            transcript.append(aria_entry)

            await safe_send({"type": "transcript", "entry": aria_entry})
            await safe_send(
                {
                    "type": "audio",
                    "audio_base64": audio_b64,
                    "mime_type": mime_type,
                    "latency_ms": latency_ms,
                }
            )
        except asyncio.CancelledError:
            # Cancelled cleanly by barge-in interruption
            return
        except (STTError, LLMError, TTSError) as exc:
            await safe_send({"type": "error", "message": str(exc)})
            await safe_send({"type": "status", "status": "listening"})
        except Exception as exc:
            await safe_send({"type": "error", "message": f"Unexpected call error: {exc}"})
            await safe_send({"type": "status", "status": "listening"})

    async def process_audio_turn(audio_b64: str, mime_type: str) -> None:
        turn_start = time.monotonic()
        try:
            await safe_send({"type": "status", "status": "thinking"})
            audio_bytes = base64.b64decode(audio_b64)
            ext = "webm" if "webm" in mime_type else "wav"
            text, detected_lang = await transcribe_audio(
                audio_bytes=audio_bytes,
                filename=f"utterance.{ext}",
                mime_type=mime_type,
                language_hint=voice_settings.get("language", "Auto-detect"),
            )
            if not text:
                await safe_send({"type": "status", "status": "listening"})
                return
            await process_customer_turn(text, turn_start, detected_lang)
        except asyncio.CancelledError:
            return
        except STTError as exc:
            await safe_send({"type": "error", "message": str(exc)})
            await safe_send({"type": "status", "status": "listening"})
        except Exception as exc:
            await safe_send({"type": "error", "message": f"Audio processing error: {exc}"})
            await safe_send({"type": "status", "status": "listening"})

    try:
        # Send session info & initial greeting
        await safe_send(
            {
                "type": "session_started",
                "call_id": call_id,
                "settings": voice_settings,
            }
        )

        greeting = _greeting_for_settings(voice_settings)
        greeting_start = time.monotonic()
        try:
            audio_b64, mime_type, tts_provider = await synthesize_speech(
                text=greeting,
                voice_id=voice_settings.get("voice", "aria_warm"),
                speed=float(voice_settings.get("speed", 1.0)),
                language=voice_settings.get("language", "Auto-detect"),
            )
            greeting_ms = round((time.monotonic() - greeting_start) * 1000)
            entry = {
                "role": "aria",
                "text": greeting,
                "timestamp": _now_ts(),
                "latency_ms": greeting_ms,
                "tts_provider": tts_provider,
            }
            transcript.append(entry)
            conversation_messages.append({"role": "assistant", "content": greeting})
            await safe_send({"type": "transcript", "entry": entry})
            await safe_send(
                {
                    "type": "audio",
                    "audio_base64": audio_b64,
                    "mime_type": mime_type,
                    "latency_ms": greeting_ms,
                }
            )
        except TTSError as exc:
            await safe_send({"type": "error", "message": str(exc)})
            await safe_send({"type": "status", "status": "listening"})

        # Main message loop
        while True:
            raw = await ws.receive_text()
            msg = json.loads(raw)
            mtype = msg.get("type")

            if mtype == "update_settings":
                new_settings = msg.get("settings") or {}
                voice_settings = save_voice_settings(new_settings)
                await safe_send({"type": "settings_updated", "settings": voice_settings})

            elif mtype == "interrupt":
                if active_turn_task and not active_turn_task.done():
                    active_turn_task.cancel()
                spoken_text = (msg.get("spoken_text") or "").strip()
                if spoken_text and transcript and transcript[-1].get("role") == "aria":
                    interrupted_line = f"{spoken_text} — [interrupted]"
                    transcript[-1]["text"] = interrupted_line
                    for cm in reversed(conversation_messages):
                        if cm.get("role") == "assistant" and cm.get("content"):
                            cm["content"] = interrupted_line
                            break
                await safe_send({"type": "status", "status": "listening"})

            elif mtype == "audio":
                if active_turn_task and not active_turn_task.done():
                    active_turn_task.cancel()
                active_turn_task = asyncio.create_task(
                    process_audio_turn(
                        msg.get("audio_base64", ""),
                        msg.get("mime_type", "audio/wav"),
                    )
                )

            elif mtype == "text":
                text = (msg.get("text") or "").strip()
                if text:
                    if active_turn_task and not active_turn_task.done():
                        active_turn_task.cancel()
                    active_turn_task = asyncio.create_task(
                        process_customer_turn(text, time.monotonic(), "unknown")
                    )

            elif mtype == "silence_timeout":
                if active_turn_task and not active_turn_task.done():
                    continue
                session_state["silence_strikes"] += 1
                lang = voice_settings.get("language", "Auto-detect")
                if lang == "Auto-detect":
                    lang = session_state.get("detected_language_label", "English")

                if session_state["silence_strikes"] == 1:
                    checkin = _silence_checkin_text(lang)
                    entry = {"role": "aria", "text": checkin, "timestamp": _now_ts()}
                    transcript.append(entry)
                    conversation_messages.append({"role": "assistant", "content": checkin})
                    await safe_send({"type": "transcript", "entry": entry})
                    try:
                        b64, mime, _ = await synthesize_speech(
                            checkin,
                            voice_id=voice_settings.get("voice", "aria_warm"),
                            speed=float(voice_settings.get("speed", 1.0)),
                            language=lang,
                        )
                        await safe_send({"type": "audio", "audio_base64": b64, "mime_type": mime})
                    except TTSError:
                        await safe_send({"type": "status", "status": "listening"})
                else:
                    goodbye = _silence_goodbye_text(lang)
                    entry = {"role": "aria", "text": goodbye, "timestamp": _now_ts()}
                    transcript.append(entry)
                    conversation_messages.append({"role": "assistant", "content": goodbye})
                    await safe_send({"type": "transcript", "entry": entry})
                    try:
                        b64, mime, _ = await synthesize_speech(
                            goodbye,
                            voice_id=voice_settings.get("voice", "aria_warm"),
                            speed=float(voice_settings.get("speed", 1.0)),
                            language=lang,
                        )
                        await safe_send(
                            {"type": "audio", "audio_base64": b64, "mime_type": mime, "auto_end": True}
                        )
                    except TTSError:
                        pass
                    await finalize_call(send_response=True)
                    break

            elif mtype == "end":
                await finalize_call(send_response=True)
                break

    except WebSocketDisconnect:
        await finalize_call(send_response=False)
    except Exception as exc:
        await safe_send({"type": "error", "message": f"Connection error: {exc}"})
        await finalize_call(send_response=False)


# ---- Static Frontend (Production build) ----

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("ws/"):
            raise HTTPException(status_code=404, detail="Not found")
        target = FRONTEND_DIST / full_path
        if target.is_file():
            return FileResponse(str(target))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
