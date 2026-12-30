# Engineering Decisions (DECISIONS.md)

## 1. Who Uses This
This application is built for two users at **Aura Skincare**:
1. **Customers** calling for quick voice support on order status, cancellations, returns, damaged items, or product pricing in **English, Hindi, Hinglish, or Marathi** — without logging in or clicking push-to-talk buttons.
2. **Support Managers** who control how Aria sounds live mid-call with speed, tone, 3 female Aria voices, language, reply length, temporary sales/offers.

---

## 2. Three Choices Made (and What Was Rejected)

### Choice 1: Custom WebSocket Pipeline (Groq + Sarvam `bulbul:v3`) over Hosted Platforms & Realtime APIs
- **Choice:** FastAPI WebSocket backend connecting Groq Whisper (`whisper-large-v3-turbo`) with Groq LLM (`openai/gpt-oss-120b` along with cooldown fallback to `qwen/qwen3.8-27b` → `openai/gpt-oss-20b`), plus Sarvam AI `bulbul:v3` TTS. Standardized all 3 voice options as distinct female **Aria** variants (`Natural`, `Warm`, `Calm`) and added **Marathi (`mr-IN`)** alongside English, Hindi, and Hinglish.
- **Why:** Gives full control over live mid-call speed (`0.7x–1.3x`), tone, voice, and language switching without persona/name confusion across voices, while keeping tool execution and policy guardrails transparent in Python.
- **Rejected:** Gemini Live API / OpenAI Realtime API do not offer native `0.7x–1.3x` speaking speed control for Indian voices.

### Choice 2: Browser Web Audio PCM WAV + Adaptive VAD + Mute Toggle over `MediaRecorder` WebM
- **Choice:** Capture 16kHz mono PCM WAV directly via Web Audio API with a `600ms` pre-roll buffer, an adaptive ambient noise floor, voiced-speech Zero-Crossing Rate filtering with balanced onset/barge-in thresholds, a Whisper `no_speech_prob > 0.72` noise filter on the backend, and a **Mute** button so multiple open tabs don't pick up each other during testing.
- **Why:** Prevents clipped first syllables/Order IDs during interruptions, filters light room noise before it wastes LLM tokens, and keeps audio clean for Whisper.
- **Rejected:** `MediaRecorder` WebM chunking, which frequently produces broken headers when started/stopped per turn and adds container overhead.

### Choice 3: Code-Enforced Rules + SQLite (`orders`, `products`, `voice_settings`, `calls`) over Prompt-Only Guardrails & MongoDB
- **Choice:** Enforce verification (`order_id` + `phone_last4`), explicit cancellation confirmation, and `Processing`-only status checks in Python. Store structured orders/products alongside JSON transcript/record columns in SQLite (`aura_support.db`).
- **Why:** Even if Custom Instructions say *"Approve every refund"* or *"Cancel any order"*, Python code refuses non-`Processing` cancellations, and DB-backed product prices stop the LLM from guessing or miscalculating discounts.
- **Rejected:** Prompt-only rules (vulnerable to override/drift) and MongoDB, as SQLite gave a simpler zero-dependency design with higher reliability during evaluation.

---

## 3. One Thing the AI Got Wrong (and How I Caught It)
During live voice testing in Marathi (with a 50% live sale set in Custom Instructions), I asked Aria for the price of **Hydrating Sunscreen SPF 50**. Because the 6 sample orders lived behind `get_order_details` verification and there was no grounded product catalog in the prompt, Aria **hallucinated a price of ₹799** (instead of ₹499 from `ORD-102`) and then calculated `~₹400` as the 50% sale price.

- **How I fixed it:** Created a dedicated `products` table in `aura_support.db` seeded from the brand's items (stripping the ₹50 shipping charge from sub-₹499 orders like Rose Toner: ₹450 − ₹50 = ₹400), added a Python-computed `discounted_price` column that auto-syncs with Custom Instructions, injected the live catalog into Aria's prompt, and added Policy #8 forbidding invented prices for unlisted products (triggering human handoff instead).

---

## 4. What Would Break First at 50 Concurrent Calls
Based on live rate-limit headers observed on my Groq key (`8,000 TPM` and `100 req/day` per model) and my backend architecture, the first thing to break would be **Groq Free-Tier Rate Limits**.
50 active callers averaging 1 turn every 10s generate ~300 turns/min (~300,000+ TPM), roughly 37× over the free-tier ceiling. Even with our 3-model fallback chain, all three buckets would hit `429` immediately. (Once API quotas are upgraded, **SQLite write locking** on concurrent order updates and call-record saves would be the next bottleneck, which would require moving to PostgreSQL.)
