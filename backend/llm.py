import json
import re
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


async def _chat_completion(
    messages: List[Dict[str, Any]],
    tools: Optional[List[Dict[str, Any]]] = None,
    temperature: float = 0.3,
    max_tokens: int = 320,
) -> Dict[str, Any]:
    if not GROQ_API_KEY:
        raise LLMError("GROQ_API_KEY is not configured. Add it to your .env file.")

    body: Dict[str, Any] = {
        "model": GROQ_LLM_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if GROQ_LLM_MODEL.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = "low"
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"

    try:
        client = _get_llm_client()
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

    if resp.status_code == 401:
        raise LLMError("Invalid GROQ_API_KEY. Please check your API key in .env.")
    if resp.status_code == 429:
        raise LLMError("Groq rate limit reached. Please wait a few seconds.")
    if resp.status_code >= 400:
        raise LLMError(f"LLM provider error ({resp.status_code}): {resp.text[:240]}")

    return resp.json()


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
    working_messages = [{"role": "system", "content": system_prompt}] + conversation_messages

    # Reinforce active language & tone right after conversation history to overcome prior-turn inertia
    active_lang = voice_settings.get("language", "Auto-detect")
    target_lang = active_lang if active_lang in ("English", "Hindi", "Hinglish", "Marathi") else turn_language_hint
    if target_lang == "Marathi":
        lang_reminder = "Reply STRICTLY in natural Marathi (मराठी, using Marathi grammar like आहे/तुम्ही/तुमचा/करा) — NOT Hindi — even if earlier turns or the customer spoke Hindi or English."
    elif target_lang == "Hindi":
        lang_reminder = "Reply STRICTLY in natural Hindi (हिन्दी) — NOT English or Marathi."
    elif target_lang == "Hinglish":
        lang_reminder = "Reply STRICTLY in natural Hinglish (Roman script Hindi-English mix)."
    elif target_lang == "English":
        lang_reminder = "Reply STRICTLY in natural English."
    else:
        lang_reminder = ""

    if lang_reminder:
        working_messages.append(
            {
                "role": "system",
                "content": f"LIVE CONTROL REMINDER FOR THIS REPLY: {lang_reminder} Tone={voice_settings.get('tone', 'Friendly')}, ReplyLength={voice_settings.get('reply_length', 'Short')}.",
            }
        )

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
                retry_data = await _chat_completion(
                    messages=working_messages
                    + [
                        {
                            "role": "system",
                            "content": "Respond directly to the customer now in 1-2 short spoken sentences.",
                        }
                    ],
                    tools=None,
                    temperature=0.35,
                    max_tokens=1024,
                )
                reply_text = (retry_data["choices"][0]["message"].get("content") or "").strip()
                reply_text = re.sub(r"[*_`#]", "", reply_text).strip()
            if not reply_text:
                reply_text = "I'm here and listening. Could you please repeat that so I can help you right away?"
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
            max_tokens=350,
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
