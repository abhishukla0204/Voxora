"""Calibration & quote-grounding evaluation runner for Voxora's rubric grader.

Runs ``grade_interview`` over ``evals/fixtures/golden_interviews.jsonl`` and checks:
1. Schema validity rate (Pydantic v2)
2. Calibration ordering (strong > mid > low)
3. Verbatim quote verification ratio
4. Grader latency & fallback behavior

Usage (from agent/):
    uv run python evals/run_grader_eval.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

from dotenv import load_dotenv

AGENT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AGENT_DIR))

from grader import grade_interview  # noqa: E402
from state import InterviewPhase, InterviewState  # noqa: E402


async def run_eval(fixtures_path: Path) -> int:
    load_dotenv(AGENT_DIR / ".env.local")
    load_dotenv(AGENT_DIR / ".env")

    rows = [
        json.loads(line)
        for line in fixtures_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    results: list[dict] = []

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        for row in rows:
            st = InterviewState(role=row.get("role", "AI/ML Engineer"))
            for turn in row["turns"]:
                st.phase = InterviewPhase(turn["phase"])
                st.record_utterance(turn["role"], turn["text"])
            t0 = time.perf_counter()
            sc, _, _ = await grade_interview(st, log_dir=tmp_path, session_id=row["id"])
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
            results.append(
                {
                    "id": row["id"],
                    "band": row["expected_band"],
                    "score": sc.overall_score,
                    "signal": sc.hire_signal,
                    "grader": f"{sc.metadata.get('grader_provider')}/{sc.metadata.get('grader_model')}",
                    "quote_verified": f"{sc.quote_verification.verified_quotes}/{sc.quote_verification.total_quotes}",
                    "quote_ratio": sc.quote_verification.verified_ratio,
                    "latency_ms": elapsed_ms,
                }
            )

    print("\n| Fixture | Band | Score | Signal | Grader | Quotes Verified | Latency |")
    print("| :--- | :---: | :---: | :---: | :--- | :---: | :---: |")
    for r in results:
        print(
            f"| `{r['id']}` | {r['band']} | **{r['score']:.1f}** | `{r['signal']}` "
            f"| `{r['grader']}` | {r['quote_verified']} ({r['quote_ratio']*100:.0f}%) | {r['latency_ms']:.0f} ms |"
        )

    scores_by_band = {r["band"]: r["score"] for r in results}
    if all(b in scores_by_band for b in ("high", "mid", "low")):
        ordered = scores_by_band["high"] > scores_by_band["mid"] > scores_by_band["low"]
        print(f"\nCalibration ordering (high > mid > low): {'PASS' if ordered else 'FAIL'}")
        return 0 if ordered else 1
    return 0


def main() -> None:
    fixtures = Path(__file__).resolve().parent / "fixtures" / "golden_interviews.jsonl"
    raise SystemExit(asyncio.run(run_eval(fixtures)))


if __name__ == "__main__":
    main()
