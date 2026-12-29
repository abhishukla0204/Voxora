<div align="center">

<img src="logo/logo-without-name.png" alt="Voxora logo" width="88" />

# Voxora

**Real-time voice-first AI/ML mock interviewer with semantic turn detection, live latency waterfall telemetry, and quote-verified rubric grading.**

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LiveKit Agents](https://img.shields.io/badge/LiveKit_Agents-1.9.7-00C7B7)
![Next.js 15](https://img.shields.io/badge/Next.js-15-000000?logo=next.js&logoColor=white)
![Deepgram](https://img.shields.io/badge/Deepgram-Nova--3_%7C_Aura--2-13EF93?logoColor=black)
![Groq + Gemini](https://img.shields.io/badge/LLM-Groq_%2B_Gemini_Failover-F55036)
![Unit Tests](https://img.shields.io/badge/Unit_Tests-14%2F14_Passing-2ea44f)
[![Live Demo](https://img.shields.io/badge/Live_Demo-voxora--gilt.vercel.app-2dd4bf?logo=vercel&logoColor=white)](https://voxora-gilt.vercel.app/)

<br />

[Live Demo](https://voxora-gilt.vercel.app/) · [Demo Video](#demo) · [Highlights](#key-highlights--topics) · [Architecture](#architecture) · [Benchmarks](#verified-benchmarks--evaluations) · [Tradeoffs](#engineering-tradeoffs) · [Quickstart](#local-development) · [Deployment](#deployment)

</div>

---

> [!IMPORTANT]
> **Built as a real-time Voice AI systems engineering project** — focused on the hard production problems behind conversational agents: thinking-pause endpointing, barge-in cancellation, deterministic multi-phase state control, bounded prompt-token memory, per-turn latency observability, and reproducible evaluation rather than a thin prompt wrapper.

## Demo

**Sound on** — live walkthrough of semantic turn detection, adaptive barge-in, latency waterfall telemetry, and quote-verified grading. *(Also available on [YouTube](https://youtu.be/K-CpFIlKgr0).)*

https://github.com/user-attachments/assets/7941da7b-6280-4bee-b781-6645d5b5cbbc

## Key Highlights & Topics

| Topic | What Voxora Implements |
| :--- | :--- |
| **Semantic Turn Detection** | Pairs `Silero VAD` with LiveKit's `inference.TurnDetector` (`v1-mini` local fallback, `v1` in cloud) and tuned endpointing (`0.6s–3.5s`) so candidates can pause mid-thought (*"umm… let me think about the complexity"*) without getting cut off. |
| **Adaptive Barge-In** | ML-based adaptive interruption handling (`resume_false_interruption=True`) cancels in-flight TTS immediately when the candidate interrupts mid-question while ignoring brief backchannels. |
| **Stateful Multi-Phase Agent** | Deterministic 4-phase handoff graph (`Icebreaker → Project Deep-Dive → ML Fundamentals → Wrap-Up`) implemented via LiveKit agent handoffs, minimum-turn gates, topic tracking, and adaptive difficulty (`foundational` / `intermediate` / `advanced`). |
| **Zero-Latency Rolling Memory** | Deterministic extractive compaction prunes older turns into `[Earlier interview memory]` inside `on_user_turn_completed` (`4.5 ms` p50 overhead, zero extra LLM calls), while keeping the full verbatim transcript separately for grading. |
| **LLM Failover & Rate-Limit Control** | Primary low-latency `Groq` inference wrapped in `llm.FallbackAdapter` with automatic failover to `Gemini` (`gemini-3.5-flash-lite`) on timeouts/429s, plus disabled speculative preemptive generation (`0` wasted cancelled LLM calls in live logs). |
| **Domain-Boosted Streaming STT** | Deepgram `Nova-3` streaming speech-to-text configured with 35 curated AI/ML keyterms (`PyTorch`, `LoRA`, `QLoRA`, `RLHF`, `DPO`, `FAISS`, `HNSW`, `KV cache`, `ONNX`, `vLLM`, `CUDA`) for higher jargon recall. |
| **Quote-Verified Rubric Grading** | Post-interview evaluator grades 5 AI/ML rubric dimensions into Pydantic v2 JSON via Gemini failover (`gemini-3.5-flash-lite → gemini-3.8-flash → Groq`) and **deterministically audits every cited quote** verbatim against the candidate transcript. |
| **Live Telemetry Waterfall** | Streams `eou`, `llm`, `tts`, `interruption`, `phase_changed`, `difficulty_changed`, `transcript_turn`, and `scorecard_ready` over LiveKit data channels (`voxora.telemetry`) into a collapsible studio debug drawer. |
| **Resume-Tailored Interviews** | Accepts a text-based PDF (`unpdf` serverless route, 4 MB max, scanned/encrypted PDF fallback prompt) or pasted resume text (`≤ 8,000` chars). Structured once inside the Python worker via `Gemini → Groq` failover (SHA-256 cached, never stored), injecting only phase-relevant slices per turn and dynamically boosting Deepgram STT keyterms with the candidate's own project/stack terms. |
| **Offline Evaluation Harness** | Reproducible scripts for cross-session p50/p95 latency & TPM reporting, synthetic grader calibration (`high > mid > low`), and Deepgram `Nova-3` WER / ML-keyterm recall comparisons. |

---

## Architecture

```mermaid
flowchart TB
    subgraph Client["Web Studio UI (Next.js 15 on Vercel)"]
        Lobby["Lobby (4 AI/ML Tracks + Depth + Optional Resume PDF/Text)"]
        ResumeAPI["POST /api/resume (unpdf Text Extraction)"]
        Room["Live WebRTC Interview Room + BarVisualizer"]
        Drawer["Collapsible Telemetry Waterfall Drawer"]
        Score["Evidence-Grounded Scorecard View (JSON / MD)"]
        TokenAPI["POST /api/token (livekit-server-sdk JWT)"]
    end

    subgraph Cloud["LiveKit Cloud (ap-south Mumbai)"]
        RTC["WebRTC Audio Room + RoomAgentDispatch"]
        DC_Tel["Data Channel: voxora.telemetry"]
        DC_Ctrl["Data Channel: voxora.control"]
    end

    subgraph Worker["Python Voice Agent Worker (LiveKit Agents 1.9.7)"]
        ResumeParser["Resume Parser (Gemini -> Groq + Keyterm Merge)"]
        VAD["Silero VAD + Adaptive Interruption"]
        EOT["Semantic TurnDetector (v1 / v1-mini)"]
        STT["Deepgram Nova-3 STT (ML + Resume Keyterms)"]
        Mem["Rolling Memory Compactor (on_user_turn_completed)"]
        FSM["4-Phase Agent State Machine (Handoff Tools)"]
        LLM["Groq LLM -> Gemini FallbackAdapter"]
        TTS["Deepgram Aura-2 TTS"]
        Metrics["LatencyRecorder (speech_id + JSONL)"]
    end

    subgraph Post["Post-Interview & Offline Evaluation"]
        TX["Full Verbatim Transcript Store"]
        Grader["Rubric Grader (Failover + Pydantic v2)"]
        Audit["Deterministic Quote Verification Audit"]
        Evals["evals/ (Latency, Calibration, WER Harness)"]
    end

    Lobby --> ResumeAPI
    ResumeAPI --> Lobby
    Lobby --> TokenAPI
    TokenAPI --> RTC
    RTC --> ResumeParser
    ResumeParser --> STT
    ResumeParser --> FSM
    ResumeParser --> DC_Tel
    Room <-->|"Streaming Audio"| RTC
    RTC <--> VAD
    VAD --> EOT
    VAD --> STT
    STT --> Mem
    Mem --> FSM
    FSM --> LLM
    LLM --> TTS
    TTS --> RTC

    Metrics --> DC_Tel
    FSM --> DC_Tel
    DC_Tel --> Drawer
    Room -->|"end_interview"| DC_Ctrl
    DC_Ctrl --> Grader

    FSM --> TX
    TX --> Grader
    Grader --> Audit
    Audit -->|"scorecard_ready"| DC_Tel
    DC_Tel --> Score
    Metrics --> Evals
```

---

## Verified Benchmarks & Evaluations

### End-to-End Voice Latency Waterfall
Measured from live voice sessions via [`agent/evals/analyze_sessions.py`](agent/evals/analyze_sessions.py) *(2 runs, client/worker in India communicating with US STT/LLM/TTS endpoints)*:

| Pipeline Stage | p50 | p95 | Notes |
| :--- | :---: | :---: | :--- |
| End-of-Utterance (EOU) | `596.8 ms` | `611.0 ms` | Includes endpointing wait |
| Transcription Finalization | `541.2 ms` | `579.3 ms` | Largest slice of EOU (India→US RTT) |
| `on_user_turn_completed` (Memory Hook) | `4.5 ms` | `7.5 ms` | Deterministic rolling compaction |
| LLM TTFT (Groq, non-cancelled) | `464.4 ms` | `697.6 ms` | `0` cancelled speculative calls |
| TTS TTFB (Aura-2, non-cancelled) | `380.5 ms` | `442.8 ms` | Sub-200ms server-side + RTT |
| **Approx. Voice-to-Voice E2E** | **`1,390.0 ms`** | **`1,467.4 ms`** | `EOU + TTFT + TTFB` |

### Grader Calibration & Quote-Grounding Audit
Measured via [`agent/evals/run_grader_eval.py`](agent/evals/run_grader_eval.py) on synthetic golden interviews in [`agent/evals/fixtures/golden_interviews.jsonl`](agent/evals/fixtures/golden_interviews.jsonl):

| Fixture | Expected Band | Score | Hire Signal | Quotes Verified |
| :--- | :---: | :---: | :---: | :---: |
| `strong_rag_engineer` | `high` | **4.0 / 5.0** | `hire` | **5/5 (100%)** |
| `mid_finetune_candidate` | `mid` | **2.0 / 5.0** | `no_hire` | **6/6 (100%)** |
| `weak_vague_candidate` | `low` | **1.0 / 5.0** | `no_hire` | **5/5 (100%)** |

> **Calibration ordering (`high > mid > low`): PASS** — **16/16 (100%)** cited evidence quotes matched verbatim against candidate transcripts.

---

## Engineering Tradeoffs

| Decision | Choice Made | Why |
| :--- | :--- | :--- |
| **Cascaded pipeline vs. native Speech-to-Speech** | Cascaded (`STT → LLM → TTS`) | Exposes independent control and instrumentation over VAD, semantic EOT, keyterm boosting, deterministic tool handoffs, and per-stage latency waterfalls. |
| **Preemptive generation** | `False` by default (configurable) | Live telemetry showed default preemptive generation triggered ~3× more LLM calls per spoken turn on interim transcripts, risking RPM/RPD throttling. Disabling it cut cancelled LLM calls to `0`. |
| **Conversation memory compaction** | Deterministic extractive summary | Adds `<8 ms` (`4.5 ms` p50) and zero extra LLM calls, keeping prompt growth bounded under tight TPM budgets while preserving the full transcript separately for grading. |
| **LLM-as-a-Judge reliability** | Pydantic v2 + verbatim quote audit + failover chain | Prevents fabricated rubric evidence by verifying every quote programmatically (`verified_ratio`), and persists the transcript *before* calling external APIs. |
| **Worker placement** | LiveKit Cloud `ap-south` (Mumbai) | Minimizes browser↔SFU↔worker WebRTC RTT locally; remaining E2E latency is dominated by cross-region STT/TTS finalization. |
| **Resume PDF parsing** | Extract text in Vercel (`unpdf`), structure in `agent/` | Keeps all LLM API keys strictly inside LiveKit Cloud Secrets, avoids wasted API calls on abandoned uploads, and fails gracefully to text paste for scanned/image-only PDFs. |

---

## Interview Tracks & Rubric Dimensions

- **Tracks (zero sign-in required):** *Applied LLM & RAG*, *ML Systems & Inference*, *Core ML & Deep Learning*, *Computer Vision* — each supports starting depth (`Foundational` / `Intermediate` / `Advanced`) and an optional text PDF upload or pasted resume (`≤ 8,000` chars) passed ephemerally through `RoomAgentDispatch` metadata.
- **Graded Rubric (1–5 scale):**
  1. `problem_framing_and_ml_intuition`
  2. `modeling_and_architecture_depth`
  3. `evaluation_and_rigor`
  4. `production_and_systems_thinking`
  5. `communication_and_clarity`

---

## Repository Structure

```text
Voxora/
├── agent/                          # Python LiveKit voice worker + Dockerfile
│   ├── agent.py                    # 4-phase handoff agents, TurnHandlingOptions, data channels
│   ├── state.py                    # Deterministic interview state machine & verbatim transcript
│   ├── memory.py                   # Zero-latency rolling context compaction
│   ├── prompts.py                  # Phase-specific voice prompts + 35 ML keyterms
│   ├── resume.py                   # Structured resume parser, cache & STT keyterm merge
│   ├── grader.py                   # Rubric grader w/ failover chain & quote audit
│   ├── metrics.py                  # speech_id-correlated telemetry & p50/p95 JSONL logs
│   ├── telemetry.py                # LiveKit voxora.telemetry data-channel publisher
│   ├── evals/                      # Latency analyzer, grader calibration & WER harness
│   └── tests/                      # Offline unit tests (14/14 passing)
└── web/                            # Next.js 15 App Router WebRTC studio UI (Tailwind v4)
    └── src/
        ├── app/api/resume/route.ts # Serverless text-PDF extraction (unpdf)
        ├── app/api/token/route.ts  # LiveKit JWT + explicit RoomAgentDispatch endpoint
        └── components/             # Lobby, InterviewRoom, TelemetryDrawer, ScorecardView
```

---

## Local Development

### Prerequisites
- Python `3.12` (managed via `uv`), Node.js `20+`, and API keys for LiveKit Cloud, Deepgram, Groq, and Google AI Studio (Gemini).

### 1. Python Voice Worker (`agent/`)
```powershell
cd agent
Copy-Item .env.example .env.local   # populate provider keys
uv sync
uv run python agent.py dev          # registers worker "voxora" for the web UI
```
*(Use `uv run python agent.py console` for terminal-only testing with mic or `Ctrl+T` text mode.)*

### 2. Next.js Web Studio (`web/`)
```powershell
cd web
Copy-Item .env.local.example .env.local   # set LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET
npm install
npm run dev
```
Open `http://localhost:3000`, pick an AI/ML track, click **Start Voice Interview**, inspect the live **Telemetry** drawer, and click **Finish & Grade** to generate your scorecard.

---

## Tests & Evaluations

```powershell
cd agent
# Offline unit tests (state machine, rolling memory, metrics correlation, grader failover, WER)
uv run python -m unittest discover -s tests -v

# Cross-session latency waterfall & TPM headroom report
uv run python evals/analyze_sessions.py --out logs/benchmark_report.md

# Live grader calibration & verbatim quote audit
uv run python evals/run_grader_eval.py

# Deepgram Nova-3 WER & ML-keyterm recall benchmark (see agent/evals/README.md)
uv run python evals/wer_eval.py --manifest evals/fixtures/audio/manifest.jsonl
```

---

## Deployment

### Voice Worker → LiveKit Cloud (`ap-south`)
```powershell
cd agent
lk cloud auth
lk agent create --region ap-south --secrets-file .env.local --ignore-empty-secrets
# Subsequent updates:
lk agent deploy
```

### Web Studio → Vercel
1. Import the repository in Vercel and set **Root Directory** to `web`.
2. Add environment variables (`Production` & `Preview`): `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `LIVEKIT_AGENT_NAME=voxora`.
3. Keep `DEEPGRAM_API_KEY`, `GROQ_API_KEY`, and `GEMINI_API_KEY` exclusively in LiveKit Cloud Secrets.
