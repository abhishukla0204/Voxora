"""Aggregate Voxora JSONL telemetry logs into a Markdown benchmark report.

Usage (from agent/):
    uv run python evals/analyze_sessions.py
    uv run python evals/analyze_sessions.py --out logs/benchmark_report.md
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    idx = (len(s) - 1) * (pct / 100.0)
    lo, hi = math.floor(idx), math.ceil(idx)
    if lo == hi:
        return round(s[lo], 1)
    return round(s[lo] * (1.0 - (idx - lo)) + s[hi] * (idx - lo), 1)


def _fmt_pair(values: list[float]) -> str:
    p50 = percentile(values, 50)
    p95 = percentile(values, 95)
    if p50 is None:
        return "n/a"
    return f"{p50:.1f} / {p95:.1f} ms (n={len(values)})"


def analyze_logs(log_dir: Path) -> dict[str, Any]:
    session_files = sorted(log_dir.glob("session_*.jsonl"))
    scorecard_files = sorted(log_dir.glob("scorecard_*.json"))

    eou_ms: list[float] = []
    tx_ms: list[float] = []
    hook_ms: list[float] = []
    ttft_ms: list[float] = []
    ttfb_ms: list[float] = []
    e2e_ms: list[float] = []
    eot_pred_ms: list[float] = []
    int_det_ms: list[float] = []

    sessions_rows: list[dict[str, Any]] = []
    total_llm = 0
    total_llm_cancelled = 0
    total_prompt_tok = 0
    total_comp_tok = 0
    total_fallbacks = 0
    total_interruptions = 0

    for sf in session_files:
        events: list[dict[str, Any]] = []
        with sf.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        events.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        if not events:
            continue

        s_llm = 0
        s_canc = 0
        s_ptok = 0
        s_e2e: list[float] = []
        s_ttft: list[float] = []
        s_ts_list: list[float] = []
        for ev in events:
            ts = ev.get("ts")
            if isinstance(ts, str):
                try:
                    s_ts_list.append(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp())
                except ValueError:
                    pass
            kind = ev.get("event")
            if kind == "eou":
                if ev.get("eou_delay_ms") is not None:
                    eou_ms.append(float(ev["eou_delay_ms"]))
                if ev.get("transcription_delay_ms") is not None:
                    tx_ms.append(float(ev["transcription_delay_ms"]))
                if ev.get("on_user_turn_completed_delay_ms") is not None:
                    hook_ms.append(float(ev["on_user_turn_completed_delay_ms"]))
            elif kind == "llm":
                s_llm += 1
                total_llm += 1
                pt = int(ev.get("prompt_tokens") or 0)
                ct = int(ev.get("completion_tokens") or 0)
                s_ptok += pt
                total_prompt_tok += pt
                total_comp_tok += ct
                if ev.get("cancelled"):
                    s_canc += 1
                    total_llm_cancelled += 1
                elif ev.get("ttft_ms") is not None:
                    val = float(ev["ttft_ms"])
                    ttft_ms.append(val)
                    s_ttft.append(val)
            elif kind == "tts":
                if not ev.get("tts_cancelled") and ev.get("tts_ttfb_ms") is not None:
                    ttfb_ms.append(float(ev["tts_ttfb_ms"]))
                if not ev.get("tts_cancelled") and ev.get("approx_e2e_ms") is not None:
                    val = float(ev["approx_e2e_ms"])
                    e2e_ms.append(val)
                    s_e2e.append(val)
            elif kind == "eot_inference":
                if ev.get("prediction_duration_ms") is not None and float(ev["prediction_duration_ms"]) > 0:
                    eot_pred_ms.append(float(ev["prediction_duration_ms"]))
            elif kind == "interruption":
                total_interruptions += int(ev.get("num_interruptions") or 0)
                if ev.get("detection_delay_ms") is not None:
                    int_det_ms.append(float(ev["detection_delay_ms"]))
            elif kind == "llm_availability_changed":
                total_fallbacks += 1

        dur_s = (max(s_ts_list) - min(s_ts_list)) if len(s_ts_list) >= 2 else 0.0
        tpm_est = round(s_ptok / (dur_s / 60.0), 0) if dur_s >= 10 else None
        sessions_rows.append(
            {
                "file": sf.name,
                "duration_s": round(dur_s, 1),
                "llm_calls": s_llm,
                "llm_cancelled": s_canc,
                "prompt_tokens": s_ptok,
                "est_prompt_tpm": tpm_est,
                "ttft_p50_ms": percentile(s_ttft, 50),
                "e2e_p50_ms": percentile(s_e2e, 50),
            }
        )

    quote_verified = 0
    quote_total = 0
    for scf in scorecard_files:
        try:
            data = json.loads(scf.read_text(encoding="utf-8"))
            qv = data.get("quote_verification") or {}
            quote_verified += int(qv.get("verified_quotes") or 0)
            quote_total += int(qv.get("total_quotes") or 0)
        except (OSError, json.JSONDecodeError):
            continue

    return {
        "session_count": len(sessions_rows),
        "scorecard_count": len(scorecard_files),
        "sessions": sessions_rows,
        "eou_ms": eou_ms,
        "tx_ms": tx_ms,
        "hook_ms": hook_ms,
        "ttft_ms": ttft_ms,
        "ttfb_ms": ttfb_ms,
        "e2e_ms": e2e_ms,
        "eot_pred_ms": eot_pred_ms,
        "int_det_ms": int_det_ms,
        "total_llm": total_llm,
        "total_llm_cancelled": total_llm_cancelled,
        "total_prompt_tok": total_prompt_tok,
        "total_comp_tok": total_comp_tok,
        "total_fallbacks": total_fallbacks,
        "total_interruptions": total_interruptions,
        "quote_verified": quote_verified,
        "quote_total": quote_total,
    }


def render_markdown(report: dict[str, Any]) -> str:
    quote_str = (
        f"{report['quote_verified']}/{report['quote_total']} "
        f"({report['quote_verified'] / report['quote_total'] * 100:.0f}%)"
        if report["quote_total"] > 0
        else "n/a (no scorecards yet)"
    )
    lines = [
        "# Voxora Benchmark Report",
        "",
        f"- **Sessions analyzed:** {report['session_count']}",
        f"- **Scorecards analyzed:** {report['scorecard_count']}",
        f"- **LLM calls / cancelled:** {report['total_llm']} / {report['total_llm_cancelled']}",
        f"- **Tokens (prompt / completion):** {report['total_prompt_tok']} / {report['total_comp_tok']}",
        f"- **Fallbacks triggered:** {report['total_fallbacks']}",
        f"- **Adaptive interruptions:** {report['total_interruptions']}",
        f"- **Grader quote verification:** {quote_str}",
        "",
        "## Latency Waterfall (p50 / p95)",
        "",
        "| Stage | p50 / p95 |",
        "| :--- | :--- |",
        f"| End-of-Utterance (EOU) | {_fmt_pair(report['eou_ms'])} |",
        f"| Transcription Finalization | {_fmt_pair(report['tx_ms'])} |",
        f"| `on_user_turn_completed` (Memory Hook) | {_fmt_pair(report['hook_ms'])} |",
        f"| EOT Model Prediction | {_fmt_pair(report['eot_pred_ms'])} |",
        f"| LLM TTFT (non-cancelled) | {_fmt_pair(report['ttft_ms'])} |",
        f"| TTS TTFB (non-cancelled) | {_fmt_pair(report['ttfb_ms'])} |",
        f"| **Approx. End-to-End** | **{_fmt_pair(report['e2e_ms'])}** |",
        "",
        "## Per-Session Breakdown (Groq 8K TPM Headroom)",
        "",
        "| Session | Duration (s) | LLM Calls (Cancelled) | Prompt Tok | Est. Prompt TPM | TTFT p50 | E2E p50 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for s in report["sessions"]:
        tpm = f"{s['est_prompt_tpm']:.0f}" if s["est_prompt_tpm"] is not None else "n/a"
        ttft = f"{s['ttft_p50_ms']:.1f} ms" if s["ttft_p50_ms"] is not None else "n/a"
        e2e = f"{s['e2e_p50_ms']:.1f} ms" if s["e2e_p50_ms"] is not None else "n/a"
        lines.append(
            f"| `{s['file']}` | {s['duration_s']:.1f} | {s['llm_calls']} ({s['llm_cancelled']}) "
            f"| {s['prompt_tokens']} | {tpm} | {ttft} | {e2e} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze Voxora session telemetry logs.")
    parser.add_argument("--logs-dir", type=Path, default=Path(__file__).resolve().parent.parent / "logs")
    parser.add_argument("--out", type=Path, default=None, help="Optional Markdown output path.")
    args = parser.parse_args()

    report = analyze_logs(args.logs_dir)
    md = render_markdown(report)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(md, encoding="utf-8")
        print(f"Wrote benchmark report to {args.out}")
    print(md)


if __name__ == "__main__":
    main()
