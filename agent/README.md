# Voxora Agent (Python)

Phase 2 voice pipeline built with `livekit-agents`, `Deepgram` (Nova-3 STT + Aura-2 TTS), and `Groq` (with optional `Gemini` OpenAI-compatible fallback via `FallbackAdapter` and post-interview rubric grading).

## Key Features
- **Semantic turn detection & adaptive interruptions:** `inference.TurnDetector(local_fallback=True)` (`v1-mini` locally in `console` mode, `v1` on LiveKit Cloud) tuned for thinking pauses (`endpointing 0.6s–3.5s`).
- **Groq free-tier quota protection:** `PREEMPTIVE_GENERATION=false` by default (toggle to `true` to A/B test latency vs. RPM burn).
- **Multi-phase interview state machine:** `IcebreakerAgent -> ProjectDeepDiveAgent -> MLFundamentalsAgent -> WrapUpAgent` via LiveKit agent handoffs, with adaptive difficulty (`foundational` / `intermediate` / `advanced`).
- **Zero-latency rolling memory:** `memory.py` compacts older turns into `[Earlier interview memory]` to stay under Groq's 8K TPM cap while retaining the full verbatim transcript separately.
- **Evidence-grounded scorecard:** `grader.py` calls Gemini (default `gemini-3.5-flash-lite` with automatic fallback to `gemini-3.8-flash` and Groq) to score 5 AI/ML rubric dimensions and deterministically audits every cited quote against the candidate transcript.
- **Telemetry:** Fixed per-turn `speech_id` correlation, cancelled-call tracking, and p50/p95 session summaries written to `logs/`.

## Setup

```powershell
# 1. Configure keys
Copy-Item .env.example .env.local
# Edit .env.local with your LiveKit, Deepgram, Groq (and optional Gemini) keys

# 2. Install deps into a pinned Python 3.12 virtualenv via uv
uv sync
```

## Run, Test & Verify

- **Offline unit tests:**
  ```powershell
  uv run python -m unittest discover -s tests -v
  ```
- **Local terminal (voice or press `Ctrl+T` for text mode):**
  ```powershell
  uv run python agent.py console
  ```
- **LiveKit Cloud web Agent Console:**
  ```powershell
  uv run python agent.py dev
  ```

Each session writes `logs/session_<ts>.jsonl`, plus (once ≥1 candidate turn is recorded) `logs/transcript_<ts>.jsonl`, `logs/scorecard_<ts>.json`, and `logs/scorecard_<ts>.md`.
