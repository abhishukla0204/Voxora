# Voxora Evaluation & Benchmark Harness

Offline and live benchmarks for quantifying Voice AI systems quality (latency, Groq TPM headroom, grader calibration, quote grounding, and STT jargon accuracy).

## 1. Latency Waterfall & Groq TPM Report
Aggregates all `agent/logs/session_*.jsonl` and `scorecard_*.json` files:
```powershell
uv run python evals/analyze_sessions.py --out logs/benchmark_report.md
```

## 2. Grader Calibration & Quote-Grounding Audit
Runs `grader.py` on 3 synthetic AI/ML interviews (`high`, `mid`, `low`) in `fixtures/golden_interviews.jsonl`, asserting `high > mid > low` ordering and measuring verbatim quote verification ratio:
```powershell
uv run python evals/run_grader_eval.py
```

## 3. STT Jargon WER & Keyterm Recall (`nova-3`)
Record 5–15 short `.wav`/`.mp3` clips containing ML terms (*LoRA, QLoRA, RLHF, FAISS, HNSW, ONNX, vLLM*) in `evals/fixtures/audio/` with a `manifest.jsonl`:
```json
{"audio": "clip1.wav", "reference": "I quantized the model to INT4 in ONNX Runtime.", "terms": ["quantized", "INT4", "ONNX Runtime"]}
```
Then run:
```powershell
uv run python evals/wer_eval.py --manifest evals/fixtures/audio/manifest.jsonl
```
