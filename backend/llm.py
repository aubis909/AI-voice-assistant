import json
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

from config import GROQ_API_KEY, GROQ_LLM_MODEL
from prompts import build_summary_prompt, build_system_prompt
from tools import TOOL_DEFINITIONS, execute_tool


class LLMError(Exception):
    pass


_llm_client: httpx.AsyncClient | None = None


def _get_llm_client() -> httpx.AsyncClient:
    global _llm_client
    if _llm_client is None or _llm_client.is_closed:
        _llm_client = httpx.AsyncClient(timeout=25.0)
    return _llm_client


FALLBACK_LLM_MODELS = [
    "openai/gpt-oss-120b",
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-20b",
]

# Tracks temporary rate-limit cooldowns per model (monotonic timestamp).
# Once a model's cooldown expires, it automatically becomes eligible again so the
# primary model (openai/gpt-oss-120b) is restored as soon as its quota refills.
_model_cooldown_until: Dict[str, float] = {}


def _parse_cooldown_seconds(resp: httpx.Response) -> float:
    retry_after = resp.headers.get("retry-after")
    if retry_after:
        try:
            return max(15.0, min(600.0, float(retry_after)))
        except ValueError:
            pass
    # Default short cooldown (65s covers 1-minute TPM reset and periodically re-checks RPD)
    return 65.0


async def _chat_completion(
    messages: List[Dict[str, Any]],
    tools: Optional[List[Dict[str, Any]]] = None,
    temperature: float = 0.3,
    max_tokens: int = 320,
) -> Dict[str, Any]:
    if not GROQ_API_KEY:
        raise LLMError("GROQ_API_KEY is not configured. Add it to your .env file.")

    ordered_models = list(dict.fromkeys([GROQ_LLM_MODEL] + FALLBACK_LLM_MODELS))
    now = time.monotonic()

    # Prefer models not currently in cooldown; if all are cooling down, still try in order
    ready_models = [m for m in ordered_models if now >= _model_cooldown_until.get(m, 0.0)]
    cooling_models = [m for m in ordered_models if m not in ready_models]
    models_to_try = ready_models + cooling_models

    client = _get_llm_client()
    last_resp: Optional[httpx.Response] = None

    for model_name in models_to_try:
        body: Dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if model_name.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "low"
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"

        try:
            resp = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json",
                },
                json=body,
            )
        except httpx.TimeoutException:
            raise LLMError("AI response timed out. Please try again.")
        except httpx.RequestError as exc:
            raise LLMError(f"Could not reach LLM provider: {exc}")

        if resp.status_code == 200:
            _model_cooldown_until.pop(model_name, None)
            return resp.json()

        last_resp = resp
        if resp.status_code == 401:
            raise LLMError("Invalid GROQ_API_KEY. Please check your API key in .env.")
        if resp.status_code == 429:
            cd = _parse_cooldown_seconds(resp)
            _model_cooldown_until[model_name] = time.monotonic() + cd
            print(
                f"[LLM] {model_name} hit 429 rate limit; cooling down {int(cd)}s and falling back...",
                flush=True,
            )
            continue
        if resp.status_code == 404:
            _model_cooldown_until[model_name] = time.monotonic() + 3600.0
            print(f"[LLM] {model_name} returned 404; trying fallback model...", flush=True)
            continue

        raise LLMError(f"LLM provider error ({resp.status_code}): {resp.text[:240]}")

    if last_resp is not None and last_resp.status_code == 429:
        raise LLMError("Groq rate limit reached across all models. Please wait a minute and try again.")
    raise LLMError(
        f"LLM provider error ({last_resp.status_code if last_resp else 'unknown'}): "
        f"{last_resp.text[:240] if last_resp else 'No response'}"
    )


async def run_agent_turn(
    conversation_messages: List[Dict[str, Any]],
    voice_settings: Dict[str, Any],
    session_state: Dict[str, Any],
    on_tool_event: Optional[Callable[[Dict[str, Any]], Any]] = None,
    turn_language_hint: str = "",
) -> Tuple[str, Dict[str, Any]]:
    """
    Runs one conversational turn with live voice_settings and tool-calling loop.
    Returns (assistant_reply_text, combined_side_effects).
    """
    system_prompt = build_system_prompt(voice_settings, turn_language_hint=turn_language_hint)
    # Reasoning models (like openai/gpt-oss-120b) count internal reasoning inside max_tokens,
    # so keep plenty of headroom to ensure the final spoken reply is never empty.
    max_tokens = 1024 if voice_settings.get("reply_length", "Short") == "Short" else 1536

    combined_effects: Dict[str, Any] = {}

    # Keep a single system message at index 0 (trailing system messages break tool calling on Qwen/Groq)
    active_lang = voice_settings.get("language", "Auto-detect")
    target_lang = active_lang if active_lang in ("English", "Hindi", "Hinglish", "Marathi") else turn_language_hint
    if target_lang == "Marathi":
        lang_reminder = "Reply STRICTLY in natural Marathi (मराठी, using Marathi grammar like आहे/तुम्ही/तुमचा/करा) — NOT Hindi — even if earlier turns or the customer spoke Hindi or English."
    elif target_lang == "Hindi":
        lang_reminder = "Reply STRICTLY in natural Hindi (हिन्दी) — NOT English or Marathi."
    elif target_lang == "Hinglish":
        lang_reminder = "Reply STRICTLY in natural Hinglish (Roman script Hindi-English mix)."
    elif target_lang == "English" and active_lang == "English":
        lang_reminder = "Reply STRICTLY in natural English."
    elif target_lang == "English":
        lang_reminder = "Match the customer's language (English if they spoke English, or Hindi/Hinglish/Marathi if they spoke an Indian language)."
    else:
        lang_reminder = ""

    final_system_prompt = system_prompt
    if lang_reminder:
        final_system_prompt += (
            f"\n\nLIVE CONTROL REMINDER FOR THIS REPLY: {lang_reminder} "
            f"Tone={voice_settings.get('tone', 'Friendly')}, ReplyLength={voice_settings.get('reply_length', 'Short')}."
        )

    working_messages = [{"role": "system", "content": final_system_prompt}] + [
        dict(m) for m in conversation_messages
    ]
    # If manager explicitly locked a language, tag a copy of the latest user turn (never mutating history
    # and never adding a trailing system message, so tool calling stays 100% reliable)
    if active_lang in ("English", "Hindi", "Hinglish", "Marathi"):
        for idx in range(len(working_messages) - 1, -1, -1):
            if working_messages[idx].get("role") == "user" and working_messages[idx].get("content"):
                style_note = (
                    "Hinglish (Roman script Hindi-English mix, NOT Devanagari/Marathi)"
                    if active_lang == "Hinglish"
                    else active_lang
                )
                working_messages[idx]["content"] = (
                    f"[Reply in {style_note} | Tone: {voice_settings.get('tone', 'Friendly')} | "
                    f"Length: {voice_settings.get('reply_length', 'Short')}]\n"
                    f"{working_messages[idx]['content']}"
                )
                break

    for _ in range(4):
        data = await _chat_completion(
            messages=working_messages,
            tools=TOOL_DEFINITIONS,
            temperature=0.35,
            max_tokens=max_tokens,
        )
        choice = data["choices"][0]["message"]
        tool_calls = choice.get("tool_calls") or []

        if not tool_calls:
            reply_text = (choice.get("content") or "").strip()
            # Clean any stray markdown artifacts just in case
            reply_text = re.sub(r"[*_`#]", "", reply_text).strip()
            if not reply_text:
                # Retry once without tools so Aria never goes silent if a reasoning model returns empty content
                retry_msgs = [dict(m) for m in working_messages]
                retry_msgs[0]["content"] += "\nRespond directly to the customer now in 1-2 short spoken sentences."
                retry_data = await _chat_completion(
                    messages=retry_msgs,
                    tools=None,
                    temperature=0.35,
                    max_tokens=1024,
                )
                reply_text = (retry_data["choices"][0]["message"].get("content") or "").strip()
                reply_text = re.sub(r"[*_`#]", "", reply_text).strip()
            if not reply_text:
                reply_text = "I'm here and listening. Could you please repeat that so I can help you right away?"

            # Hard locked-language script guard (0 extra tokens unless the model disobeys the manager's locked language)
            if active_lang in ("English", "Hinglish") and re.search(r"[\u0900-\u097F]", reply_text):
                target_label = "natural English" if active_lang == "English" else "natural Hinglish using ONLY Roman/Latin letters (no Devanagari)"
                fix_data = await _chat_completion(
                    messages=[
                        {"role": "system", "content": f"Rewrite the assistant reply into {target_label}. Keep the exact same meaning, numbers, and policy stance. Output ONLY the spoken reply."},
                        {"role": "user", "content": reply_text},
                    ],
                    tools=None,
                    temperature=0.2,
                    max_tokens=512,
                )
                fixed = re.sub(r"[*_`#]", "", (fix_data["choices"][0]["message"].get("content") or "").strip())
                if fixed:
                    reply_text = fixed
            elif active_lang == "Marathi" and re.search(r"\b(है|हूँ|हैं|कृपया बताएं|आपका|आपकी)\b", reply_text):
                fix_data = await _chat_completion(
                    messages=[
                        {"role": "system", "content": "Rewrite the assistant reply into natural conversational Marathi (मराठी, Devanagari script). Keep the exact same meaning, numbers, and policy stance. Output ONLY the spoken reply."},
                        {"role": "user", "content": reply_text},
                    ],
                    tools=None,
                    temperature=0.2,
                    max_tokens=512,
                )
                fixed = re.sub(r"[*_`#]", "", (fix_data["choices"][0]["message"].get("content") or "").strip())
                if fixed:
                    reply_text = fixed

            conversation_messages.append({"role": "assistant", "content": reply_text})
            return reply_text, combined_effects

        # Append assistant tool-call message
        assistant_msg = {
            "role": "assistant",
            "content": choice.get("content") or "",
            "tool_calls": tool_calls,
        }
        working_messages.append(assistant_msg)
        conversation_messages.append(assistant_msg)

        for tc in tool_calls:
            fn_name = tc["function"]["name"]
            raw_args = tc["function"].get("arguments") or "{}"
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except json.JSONDecodeError:
                parsed_args = {}

            result, effects = execute_tool(fn_name, parsed_args, session_state)
            combined_effects.update(effects)

            event = {
                "timestamp": datetime.now(timezone.utc).strftime("%H:%M:%S"),
                "tool": fn_name,
                "args": parsed_args,
                "result": result,
            }
            session_state.setdefault("tool_events", []).append(event)
            if on_tool_event:
                maybe_coro = on_tool_event(event)
                if hasattr(maybe_coro, "__await__"):
                    await maybe_coro

            tool_msg = {
                "role": "tool",
                "tool_call_id": tc["id"],
                "name": fn_name,
                "content": json.dumps(result),
            }
            working_messages.append(tool_msg)
            conversation_messages.append(tool_msg)

    fallback = "I am sorry, I had trouble completing that request. Let me connect you with a support specialist."
    conversation_messages.append({"role": "assistant", "content": fallback})
    return fallback, combined_effects


async def generate_call_record(
    transcript: List[Dict[str, Any]],
    tool_events: List[Dict[str, Any]],
    voice_settings: Dict[str, Any],
    session_state: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Generates the structured post-call JSON record matching the assessment schema.
    """
    unique_tools = list(dict.fromkeys([t["tool"] for t in tool_events]))
    default_record = {
        "call_id": session_state.get("call_id", "CALL-0001"),
        "customer_intent": "GENERAL_INQUIRY",
        "order_id": session_state.get("verified_order_id"),
        "customer_verified": bool(session_state.get("customer_verified", False)),
        "resolution_status": "ESCALATED" if session_state.get("handed_off_to_human") else "RESOLVED",
        "tools_used": unique_tools,
        "handed_off_to_human": bool(session_state.get("handed_off_to_human", False)),
        "language": session_state.get("detected_language_label", "English"),
        "customer_sentiment": "NEUTRAL",
        "voice_settings": {
            "speed": voice_settings.get("speed", 1.0),
            "tone": voice_settings.get("tone", "Friendly"),
            "reply_length": voice_settings.get("reply_length", "Short"),
        },
        "call_summary": "Customer spoke with Aria regarding Aura Skincare support.",
    }

    if not transcript or not GROQ_API_KEY:
        return default_record

    prompt = build_summary_prompt(transcript, tool_events, voice_settings, session_state)
    try:
        data = await _chat_completion(
            messages=[
                {"role": "system", "content": "You output strictly valid JSON and nothing else."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=1024,
        )
        raw = (data["choices"][0]["message"].get("content") or "").strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE).strip()
        parsed = json.loads(raw)

        # Enforce ground truth fields from backend state so the LLM can never hallucinate verification/tools
        parsed["call_id"] = session_state.get("call_id", default_record["call_id"])
        parsed["customer_verified"] = bool(session_state.get("customer_verified", False))
        parsed["handed_off_to_human"] = bool(session_state.get("handed_off_to_human", False))
        parsed["tools_used"] = unique_tools
        if session_state.get("verified_order_id") and not parsed.get("order_id"):
            parsed["order_id"] = session_state["verified_order_id"]
        parsed["voice_settings"] = default_record["voice_settings"]
        return parsed
    except Exception:
        return default_record
