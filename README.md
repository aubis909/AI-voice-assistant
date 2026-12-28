# Aria — Aura Skincare AI Voice Agent & Control Panel

Browser-based real-time voice support agent (**Aria**) for **Aura Skincare**, built with **React (Vite) + FastAPI + WebSockets**, powered by **Groq** (Whisper STT + Llama 3.3 70B LLM) and **Sarvam AI / Edge Neural TTS**, with SQLite persistence.

## Architecture

```
Browser (Chrome)                                   FastAPI Backend (Python)
┌──────────────────────────────────┐               ┌────────────────────────────────────────┐
│ Web Audio API Mic + Adaptive VAD │  WS /ws/call  │ STT: Groq whisper-large-v3-turbo       │
│ (Barge-in + Silence Check-in)    │ ────────────▶ │ LLM: Groq llama-3.3-70b-versatile      │
│                                  │               │      ├── get_order_details (verified)  │
│ Voice Control Panel (Live Sync)  │ ────────────▶ │      ├── cancel_order (code-enforced)  │
│ (Speed, Tone, Voice, Lang, etc.) │               │      └── transfer_to_human (handoff)   │
│                                  │  Base64 Audio │ TTS: Sarvam bulbul:v2 (Edge fallback)  │
│ Audio Player + Live Transcript   │ ◀──────────── │                                        │
└──────────────────────────────────┘               │ SQLite: orders, voice_settings, calls  │
                                                   └────────────────────────────────────────┘
```

## Key Features
- **Natural Real-Time Voice Calls:** Hands-free Web Audio VAD with 300ms pre-roll, barge-in interruption (with noise-floor protection so light background noise does not cut Aria off), silence check-in & polite auto-hangup, and English / Hindi / Hinglish support.
- **Live Voice Control Panel:** Speaking speed (`0.7x–1.3x`), Tone (`Friendly`, `Formal`, `Empathetic`), 3 Voices with live **Preview**, Language (`Auto-detect`, `English`, `Hindi`, `Hinglish`), Reply length (`Short`/`Detailed`), and Custom Instructions — all apply **live mid-call** from Aria's next reply, persist across refreshes, and never override brand policies.
- **Guardrails & Code-Enforced Tools:** Strict caller verification (`order_id` + last 4 digits of phone), explicit confirmation before cancelling, and Python-enforced `Processing`-only cancellation rules in `backend/tools.py`.
- **Call Records & History:** Full timestamped transcripts, per-reply latency, executed tool logs, and structured JSON call records persisted in SQLite.
- **Make It Your Own — Option A (Manager Dashboard):**
  I chose the **Manager Dashboard** because it directly serves the second persona in the brief — the support manager at Aura Skincare. After configuring Aria's voice and policies, a manager needs an at-a-glance operational view of call volume, autonomous resolution rate, average latency, top customer intents, and a prioritized queue of escalated/frustrated calls needing human follow-up.

## Local Setup

### 1. Prerequisites
- Python 3.11+
- Node.js 18+
- A free **Groq API Key** from [console.groq.com](https://console.groq.com)
- *(Optional, recommended for best Indian English/Hindi/Hinglish voice quality)* A free **Sarvam AI API Key** from [dashboard.sarvam.ai](https://dashboard.sarvam.ai). If left blank, the app automatically falls back to Microsoft Edge Neural TTS.

### 2. Configure Environment Variables
```bash
cp .env.example .env
# Edit .env and add your GROQ_API_KEY (and optional SARVAM_API_KEY)
```

### 3. Run the Backend
```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r backend/requirements.txt
uvicorn main:app --app-dir backend --reload --port 8000
```

### 4. Run the Frontend (Development)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` in Chrome.

### 5. Single-Service Production Build (Render / Railway / Fly.io)
```bash
cd frontend && npm install && npm run build
cd ..
uvicorn main:app --app-dir backend --host 0.0.0.0 --port 8000
```
FastAPI automatically serves `frontend/dist` when present. A `Dockerfile` is also included for one-click deployment on Render, Railway, or Fly.io.
