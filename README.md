# Voxora

A real-time, voice-first **AI/ML Engineer Mock Interviewer** built as a Voice AI systems engineering project on **LiveKit Agents (Python)**, **Deepgram (Nova-3 STT + Aura-2 TTS)**, **Groq** (with automatic **Gemini** failover), and a **Next.js** WebRTC studio UI.

> **\$0/mo stack** — LiveKit Cloud Build, Deepgram \$200 credit, Groq free tier, Gemini API free tier, and Vercel Hobby.

## Architecture

```text
Browser (Next.js on Vercel)  <-- WebRTC + voxora.telemetry/control -->  LiveKit Cloud (ap-south)
                                                                                 |
                                                                      Python Agent Worker (agent/)
                                                                ┌────────────────┴────────────────┐
                                                                │ Silero VAD                      │
                                                                │ inference.TurnDetector (v1/mini)│
                                                                │ Deepgram Nova-3 (35 ML keyterms)│
                                                                │ Groq LLM -> Gemini Fallback     │
                                                                │ Deepgram Aura-2 TTS             │
                                                                └────────────────┬────────────────┘
                                                                                 |
                                                ┌────────────────────────────────┴────────────────────────────────┐
                                                │ 4-Phase Handoff State Machine (Icebreaker → Deep-Dive →         │
                                                │ ML Fundamentals → Wrap-Up) + Zero-Latency Rolling Memory        │
                                                │ Post-Interview Evidence-Grounded Grader (quote verification)    │
                                                └─────────────────────────────────────────────────────────────────┘
```

## Key Engineering Highlights
- **Semantic turn-taking & barge-in:** `inference.TurnDetector(local_fallback=True)` + adaptive interruption handling so *"umm... let me think..."* pauses never get cut off, while intentional interruptions stop TTS immediately.
- **Groq free-tier survival:** `PREEMPTIVE_GENERATION=false` (eliminated speculative LLM calls, `0` cancelled calls in live logs) + zero-latency rolling context compaction (`4.5 ms` p50 hook overhead) + automatic `FallbackAdapter` failover to Gemini.
- **Deterministic quote verification:** `grader.py` scores 5 AI/ML rubric dimensions via Pydantic v2 and verifies every cited quote verbatim against the candidate transcript.
- **Live telemetry waterfall:** Agent streams `eou`, `llm`, `tts`, `interruption`, `phase_changed`, `difficulty_changed`, `transcript_turn`, and `scorecard_ready` over LiveKit data channel topic `voxora.telemetry` directly into the collapsible UI debug drawer.

## Verified Benchmarks (Real Sessions + Eval Harness)

*From `agent/evals/analyze_sessions.py` (2 live runs from India → US API endpoints):*

| Stage | p50 / p95 |
| :--- | :--- |
| End-of-Utterance (EOU) | `596.8 / 611.0 ms` |
| Transcription Finalization | `541.2 / 579.3 ms` |
| `on_user_turn_completed` (Memory Hook) | `4.5 / 7.5 ms` |
| LLM TTFT (Groq, non-cancelled) | `464.4 / 697.6 ms` |
| TTS TTFB (Aura-2, non-cancelled) | `380.5 / 442.8 ms` |
| **Approx. End-to-End** | **`1,390.0 / 1,467.4 ms`** |

*From `agent/evals/run_grader_eval.py` (calibration + verbatim quote grounding):*

| Fixture | Band | Score | Signal | Quotes Verified |
| :--- | :---: | :---: | :---: | :---: |
| `strong_rag_engineer` | high | **4.0** | `hire` | **5/5 (100%)** |
| `mid_finetune_candidate` | mid | **2.0** | `no_hire` | **6/6 (100%)** |
| `weak_vague_candidate` | low | **1.0** | `no_hire` | **5/5 (100%)** |

## Repository Structure

```text
Voxora/
├── agent/              # Python LiveKit voice worker + Dockerfile
│   ├── agent.py        # 4-phase handoff agents, TurnHandlingOptions, data channels
│   ├── state.py        # Deterministic interview state machine & transcript store
│   ├── memory.py       # Zero-latency rolling context compaction (Groq 8K TPM)
│   ├── grader.py       # Gemini/Groq rubric grader w/ failover & quote audit
│   ├── metrics.py      # Fixed speech_id correlation & p50/p95 JSONL telemetry
│   ├── telemetry.py    # LiveKit voxora.telemetry data-channel publisher
│   ├── evals/          # Session analyzer, grader eval & Deepgram WER harness
│   └── tests/          # Offline unit tests (11/11 passing)
└── web/                # Next.js App Router WebRTC studio UI (Tailwind v4)
    └── src/
        ├── app/api/token/route.ts
        └── components/ # Lobby, InterviewRoom, TelemetryDrawer, ScorecardView
```

## Run Locally (Full Stack)

1. **Terminal 1 — Python voice worker (`agent/`):**
   ```powershell
   cd agent
   Copy-Item .env.example .env.local   # fill keys once
   uv sync
   uv run python agent.py dev
   ```
   *(For terminal-only testing without the browser: `uv run python agent.py console`.)*

2. **Terminal 2 — Next.js studio UI (`web/`):**
   ```powershell
   cd web
   Copy-Item .env.local.example .env.local   # copy LIVEKIT_URL / KEY / SECRET
   npm install
   npm run dev
   ```
   Open `http://localhost:3000`, pick an AI/ML track, click **Start Voice Interview**, allow mic access, and click **Finish & Grade** when done to see your live quote-verified scorecard!

## Tests & Evals

```powershell
cd agent
uv run python -m unittest discover -s tests -v
uv run python evals/analyze_sessions.py --out logs/benchmark_report.md
uv run python evals/run_grader_eval.py
```

## Deploy (\$0/mo)

### 1. Voice Worker → LiveKit Cloud (`ap-south` Mumbai)
```powershell
cd agent
lk cloud auth
lk agent create --region ap-south --secrets-file .env.local
# Later updates:
lk agent deploy
```

### 2. Web Studio UI → Vercel
1. Push this repo to GitHub.
2. Import it in [Vercel](https://vercel.com), set **Root Directory** to `web`.
3. Add environment variables: `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, and `LIVEKIT_AGENT_NAME=voxora`.
4. Deploy — you now have a shareable HTTPS URL with zero login wall.
