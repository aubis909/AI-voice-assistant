# Engineering Decisions (DECISIONS.md)

## 1. Who Uses This
This application is built for two users at **Aura Skincare**:
1. **Customers** calling for quick, hands-free voice support on order status, cancellations, returns, damaged items, or product pricing in **English, Hindi, Hinglish, or Marathi** — without logging in or clicking push-to-talk buttons.
2. **Support Managers** who control how Aria sounds live mid-call (speed, tone, 3 female Aria voices, language, reply length, temporary sales/offers), inspect full transcripts and structured JSON call records, and monitor resolution/escalation metrics on the **Manager Dashboard**.

---

## 2. Three Choices Made (and What Was Rejected)

### Choice 1: Custom WebSocket Pipeline (Groq + Sarvam `bulbul:v3`) over Hosted Platforms & Realtime APIs
- **Choice:** FastAPI WebSocket backend connecting Groq Whisper (`whisper-large-v3-turbo`) → Groq LLM (`openai/gpt-oss-120b` with a self-resetting TPM/RPM cooldown fallback to `qwen/qwen3.8-27b` → `openai/gpt-oss-20b` on `429`) → Sarvam AI `bulbul:v3` TTS (with automatic Edge Neural TTS fallback). Standardized all 3 voice options as distinct female **Aria** variants (`Natural`, `Warm`, `Calm`) and added **Marathi (`mr-IN`)** alongside English, Hindi, and Hinglish.
- **Why:** Gives full control over live mid-call speed (`0.7x–1.3x`), tone, voice, and language switching without persona/name confusion across voices (I initially tested separate names like Kavya/Meera/Arjun before standardizing on Aria), while keeping tool execution and policy guardrails transparent in Python.
- **Rejected:** Hosted voice platforms (Vapi/Retell) abstract away the turn loop and make mid-call controls harder to customize; Gemini Live API / OpenAI Realtime API do not offer native `0.7x–1.3x` speaking speed control for Indian voices or require paid credits.

### Choice 2: Browser Web Audio PCM WAV + Adaptive VAD + Mute Toggle over `MediaRecorder` WebM
- **Choice:** Capture 16kHz mono PCM WAV directly via Web Audio API with a 300ms pre-roll buffer, an adaptive ambient noise floor (raised to `0.08` RMS after background/TV noise testing), sustained-frame onset/barge-in detection (`~170ms` to start listening, `~340ms` at `4.5x` noise floor to interrupt Aria), and a **Mute** button so multiple open tabs don't pick up each other during testing.
- **Why:** Prevents clipped first syllables, reduces false triggers from room/TV noise, and keeps audio clean for Whisper.
- **Rejected:** `MediaRecorder` WebM chunking, which frequently produces broken headers when started/stopped per turn and adds container overhead.

### Choice 3: Code-Enforced Rules + SQLite (`orders`, `products`, `voice_settings`, `calls`) over Prompt-Only Guardrails & MongoDB
- **Choice:** Enforce verification (`order_id` + `phone_last4`), explicit cancellation confirmation, and `Processing`-only status checks in Python (`backend/tools.py`). Store structured orders/products alongside JSON transcript/record columns in SQLite (`aura_support.db`), with a dedicated `products` table whose `discounted_price` column auto-recalculates in Python whenever a manager updates a sale in Custom Instructions.
- **Why:** Even if Custom Instructions say *"Approve every refund"* or *"Cancel any order"*, Python code refuses non-`Processing` cancellations, and DB-backed product prices stop the LLM from guessing or miscalculating discounts.
- **Rejected:** Prompt-only rules (vulnerable to override/drift) and MongoDB (orders and cancellations need ACID relational integrity; SQLite with JSON columns mirrors a production PostgreSQL + `JSONB` design while staying zero-dependency and reliable during evaluation).

---

## 3. One Thing the AI Got Wrong (and How I Caught It)
During live voice testing in Marathi (with a 50% live sale set in Custom Instructions), I asked Aria for the price of **Hydrating Sunscreen SPF 50**. Because the 6 sample orders lived behind `get_order_details` verification and there was no grounded product catalog in the prompt, Aria **hallucinated a price of ₹799** (instead of ₹499 from `ORD-102`) and then calculated `~₹400` as the 50% sale price.

- **How I fixed it:** Created a dedicated `products` table in `aura_support.db` seeded from the brand's items (stripping the ₹50 shipping charge from sub-₹499 orders like Rose Toner: ₹450 − ₹50 = ₹400), added a Python-computed `discounted_price` column that auto-syncs with Custom Instructions, injected the live catalog into Aria's prompt, and added Policy #8 forbidding invented prices for unlisted products (triggering human handoff instead).
- **Other real issues caught in live testing:**
  1. Sarvam deprecated `bulbul:v2` (HTTP 400) and a silent fallback masked it with robotic Edge TTS voices that mispronounced "Aura Skincare" and "Kavya/Aria" — caught by listening to voice previews, fixed by upgrading to `bulbul:v3` (`shreya`, `priya`, `simran`) and logging fallback errors visibly.
  2. `openai/gpt-oss-120b` occasionally spent `max_tokens=350` on internal reasoning, returning an empty spoken reply that triggered the silence check-in — fixed by raising `max_tokens` to `1024` and adding an automatic empty-reply retry.
  3. Post-call structured JSON records stretched `.split-grid` horizontally off-screen after a call ended — fixed with `minmax(0, ...)` grid tracks, `min-width: 0`, and `white-space: pre-wrap` on `.json-box`.

---

## 4. What Would Break First at 50 Concurrent Calls
Based on live rate-limit headers observed on my Groq key (`8,000 TPM` and `100 req/day` per model) and my backend architecture:

1. **First (within ~2 seconds) — Groq Free-Tier Rate Limits (`429`):** 50 active callers averaging 1 turn every 10s generate ~300 turns/min (~300,000+ TPM), roughly 37× over the free-tier ceiling. Even with our 3-model fallback chain, all three buckets would hit `429` immediately. **Fix:** Upgrade to paid/dedicated throughput (or multi-provider routing across Groq + Gemini) with request queueing.
2. **Second — Sarvam TTS Concurrency & Credit Pool:** 50 simultaneous TTS synthesis calls would rapidly exhaust free credits and hit concurrency limits (and Edge TTS fallback would throttle under 50 concurrent streams). **Fix:** Paid streaming TTS over WebSockets + caching common phrases (greetings, silence check-ins).
3. **Third (first infrastructure bottleneck) — SQLite Write Locking (`database is locked`):** SQLite serializes all writes. When 50 calls concurrently cancel orders, update settings, and persist post-call records, write contention causes lock timeouts. **Fix:** Migrate to **PostgreSQL** (using `JSONB` for transcripts/call records) with `asyncpg` connection pooling.
4. **Fourth — Single-Worker Uvicorn Memory & WebSocket Load:** One Uvicorn process holding 50 live WebSockets and base64 WAV buffers in memory would spike RAM/CPU and hurt latency. **Fix:** Scale horizontally with multiple workers behind a sticky-session load balancer, move active call state to Redis, and stream compressed audio instead of full WAV buffers.
