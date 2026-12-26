# Voxora Agent (Python)

Real-time voice pipeline built with `livekit-agents`, **Deepgram** (`Nova-3` STT + `Aura-2` TTS), and **Groq** (with automatic **Gemini** failover via `FallbackAdapter` and post-interview rubric grading).

## Key Features
- **Semantic turn detection & adaptive interruptions:** `inference.TurnDetector(local_fallback=True)` (`v1-mini` locally in `console` mode, `v1` on LiveKit Cloud) tuned for thinking pauses (`endpointing 0.6s–3.5s`).
- **Rate-limit & latency control:** `PREEMPTIVE_GENERATION=false` by default (toggle to `true` to A/B test latency vs. speculative LLM calls).
- **Multi-phase interview state machine:** `IcebreakerAgent → ProjectDeepDiveAgent → MLFundamentalsAgent → WrapUpAgent` via LiveKit agent handoffs, with adaptive difficulty (`foundational` / `intermediate` / `advanced`).
- **Zero-latency rolling memory:** `memory.py` compacts older turns into `[Earlier interview memory]` to bound prompt tokens while retaining the full verbatim transcript separately.
- **Evidence-grounded scorecard:** `grader.py` uses Gemini failover (`gemini-3.5-flash-lite → gemini-3.8-flash → Groq`) to score 5 AI/ML rubric dimensions and deterministically audits every cited quote against the candidate transcript.
- **Telemetry:** Fixed per-turn `speech_id` correlation, cancelled-call tracking, and p50/p95 session summaries written to `logs/` and streamed over `voxora.telemetry`.

## Setup

```powershell
Copy-Item .env.example .env.local
# Edit .env.local with your LiveKit, Deepgram, Groq (and optional Gemini) keys
uv sync
```

## Run, Test & Evaluate

```powershell
# Offline unit tests
uv run python -m unittest discover -s tests -v

# Local terminal (voice or press Ctrl+T for text mode)
uv run python agent.py console

# LiveKit Cloud worker (connects to web UI)
uv run python agent.py dev
```

Each session writes `logs/session_<ts>.jsonl`, plus (once ≥1 candidate turn is recorded) `logs/transcript_<ts>.jsonl`, `logs/scorecard_<ts>.json`, and `logs/scorecard_<ts>.md`.
