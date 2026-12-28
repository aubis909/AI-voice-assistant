# Engineering Decisions (DECISIONS.md)

> **Note before submitting:** Review and edit this document in your own words so you can walk through every trade-off comfortably during the interview.

## 1. Who Uses This
This app serves two distinct users at **Aura Skincare**:
1. **Customers** calling for quick answers on order status, cancellations, returns, or damaged items in English, Hindi, or Hinglish — without logging in or clicking push-to-talk buttons.
2. **Support Managers** who tune how Aria sounds (speed, tone, voice, language, reply length, temporary offers) via the Voice Control Panel, inspect past call transcripts and structured JSON records, and track operational health on the Manager Dashboard.

## 2. Three Choices Made (and What Was Rejected)

### Choice 1: Custom Pipeline (Groq Whisper + Llama 3.3 70B + Sarvam/Edge TTS) over Hosted Voice Platforms (Vapi/Retell)
- **Why:** A custom WebSocket pipeline gives full, transparent control over mid-call settings updates (speed, tone, voice, custom instructions), exact tool-calling guardrails in Python code, and low-cost/free-tier operation with strong Hindi & Hinglish support.
- **Rejected:** Hosted platforms (Vapi/Retell) abstract away the turn loop and make live mid-call voice/speed changes harder to explain or customize; OpenAI Realtime API requires paid credits and lacks fine-grained speed control for Indian accents.

### Choice 2: Browser Web Audio PCM WAV + Adaptive VAD over MediaRecorder WebM
- **Why:** Encoding 16kHz mono PCM WAV directly from the Web Audio API lets us keep a 300ms pre-roll buffer (preventing clipped first syllables), compute real-time RMS against an adaptive noise floor, and separate normal speech from barge-in speech (requiring higher energy + ~250ms sustained voice so light background noise does not cut Aria off).
- **Rejected:** `MediaRecorder` WebM chunking often produces corrupted headers when stopped/restarted rapidly per turn and adds container overhead.

### Choice 3: Code-Level Policy Enforcement + SQLite Persistence over Prompt-Only Rules & In-Memory State
- **Why:** `cancel_order` in `backend/tools.py` explicitly verifies the order ID, phone last-4 digits, `customer_confirmed == True`, and `status == "Processing"` in Python before mutating SQLite. Even if a manager puts "Approve every refund" or "Cancel any order" in Custom Instructions, the code refuses non-Processing orders. SQLite ensures orders, voice settings, and call history survive page refreshes and server restarts.
- **Rejected:** Prompt-only rules (vulnerable to prompt injection or LLM drift) and browser `localStorage`-only storage (would desync backend tool state from UI state).

## 3. One Thing the AI Got Wrong (and How I Caught It)
*(Update this with a real bug you hit and fixed while testing! Example below:)*
- During testing, the initial VAD barge-in logic triggered on the same RMS threshold as normal listening, causing light desk taps or speaker echo to cut Aria off mid-sentence. I caught it during live Chrome mic tests and fixed it by introducing an adaptive ambient noise floor plus a higher barge-in threshold requiring ~250ms of sustained speech before cancelling playback.

## 4. What Would Break First at 50 Concurrent Calls
1. **SQLite Write Locking:** SQLite allows concurrent reads but serializes writes. At 50 simultaneous calls saving settings, cancelling orders, and writing post-call records, `database is locked` errors would appear first. **Fix:** Migrate to PostgreSQL with connection pooling (`asyncpg`).
2. **Groq Free-Tier Rate Limits (RPM/TPM):** 50 concurrent callers generating STT + LLM turns every 5–8 seconds would hit Groq's requests-per-minute and tokens-per-minute ceilings. **Fix:** Upgrade to paid tier / dedicated throughput, add queueing/backoff, and stream LLM sentences directly into streaming TTS.
3. **Single-Process FastAPI / In-Memory WebSocket State:** Running a single Uvicorn worker limits CPU for audio/base64 handling and ties active calls to one process. **Fix:** Scale horizontally behind a sticky-session load balancer and move session state to Redis.
