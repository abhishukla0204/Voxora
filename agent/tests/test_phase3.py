"""Offline unit tests for Voxora Phase 3 metrics, telemetry, grader failover, and evals."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

AGENT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AGENT_DIR))

from evals.analyze_sessions import analyze_logs, render_markdown  # noqa: E402
from evals.wer_eval import compute_keyword_recall, compute_wer  # noqa: E402
from grader import grade_interview, save_transcript  # noqa: E402
from metrics import LatencyRecorder  # noqa: E402
from state import InterviewState  # noqa: E402
from telemetry import TelemetryPublisher  # noqa: E402


class TestPhase3MetricsAndTelemetry(unittest.TestCase):
    def test_eot_and_interruption_fields_and_callback(self) -> None:
        events: list[tuple[str, dict]] = []
        with tempfile.TemporaryDirectory() as tmp:
            rec = LatencyRecorder(
                log_dir=Path(tmp),
                session_id="p3",
                on_event=lambda t, p: events.append((t, p)),
            )
            rec.record_metric(
                SimpleNamespace(
                    type="eot_inference_metrics",
                    total_duration=0.120,
                    detection_delay=0.045,
                    prediction_duration=0.031,
                    num_requests=4,
                    metadata=SimpleNamespace(model_name="turn-detector-v1-mini"),
                )
            )
            rec.record_metric(
                SimpleNamespace(
                    type="interruption_metrics",
                    num_interruptions=2,
                    num_backchannels=1,
                    prediction_duration=0.029,
                    detection_delay=0.810,
                    num_requests=10,
                    metadata=SimpleNamespace(model_name="adaptive interruption"),
                )
            )
            summary = rec.write_summary()
            self.assertEqual(summary["interruptions"], 2)

            eot_evt = dict(events)["eot_inference"]
            self.assertEqual(eot_evt["prediction_duration_ms"], 31.0)
            self.assertEqual(eot_evt["num_requests"], 4)
            self.assertEqual(eot_evt["model_name"], "turn-detector-v1-mini")

            int_evt = dict(events)["interruption"]
            self.assertEqual(int_evt["num_backchannels"], 1)
            self.assertEqual(int_evt["detection_delay_ms"], 810.0)

    def test_telemetry_publisher_noop_without_room(self) -> None:
        pub = TelemetryPublisher(None)
        pub.emit("phase_changed", {"phase": "icebreaker"})
        fake_disconnected = SimpleNamespace(
            local_participant=SimpleNamespace(publish_data=AsyncMock()),
            isconnected=lambda: False,
        )
        pub2 = TelemetryPublisher(fake_disconnected)
        pub2.emit("phase_changed", {"phase": "wrap_up"})
        fake_disconnected.local_participant.publish_data.assert_not_called()

        # Regression test: livekit.rtc.Room raises if local_participant is read before connect().
        class UnconnectedRoom:
            def isconnected(self) -> bool:
                return False

            @property
            def local_participant(self):
                raise RuntimeError("cannot access local participant before connecting")

        TelemetryPublisher(UnconnectedRoom()).emit("phase_changed", {"phase": "icebreaker"})

        class RaisingConnectedRoom:
            def isconnected(self) -> bool:
                return True

            @property
            def local_participant(self):
                raise RuntimeError("cannot access local participant before connecting")

        TelemetryPublisher(RaisingConnectedRoom()).emit("session_summary", {"summary": {}})


class TestGraderFallback(unittest.TestCase):
    def test_falls_back_to_second_candidate_and_saves_transcript_first(self) -> None:
        st = InterviewState()
        st.record_utterance("interviewer", "Describe an ML project.")
        st.record_utterance("candidate", "I evaluated RAG recall at 10 with FAISS.")

        good_json = json.dumps(
            {
                "overall_score": 3.5,
                "hire_signal": "lean_hire",
                "summary": "Good retrieval awareness.",
                "criteria": [
                    {
                        "name": "evaluation_and_rigor",
                        "score": 4,
                        "rationale": "Named concrete retrieval metric.",
                        "evidence_quotes": ["evaluated RAG recall at 10 with FAISS"],
                        "improvement_tip": "Add latency targets.",
                    }
                ],
                "top_strengths": ["Retrieval metric focus"],
                "priority_gaps": ["Missing latency budget"],
                "suggested_next_drill": "Design a latency ablation.",
            }
        )
        call_count = 0

        class FakeCompletions:
            async def create(self, **kwargs):
                nonlocal call_count
                call_count += 1
                if call_count == 1:
                    raise RuntimeError("503 overloaded")
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content=good_json))]
                )

        class FakeClient:
            def __init__(self, **kwargs) -> None:
                self.chat = SimpleNamespace(completions=FakeCompletions())

            async def close(self) -> None:
                return None

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            env_patch = {
                "GEMINI_API_KEY": "fake-gemini",
                "GEMINI_GRADER_MODEL": "gemini-3.8-flash",
                "GEMINI_MODEL": "gemini-3.5-flash-lite",
                "GROQ_API_KEY": "",
            }
            with patch.dict("os.environ", env_patch, clear=False), patch(
                "grader.AsyncOpenAI", FakeClient
            ):
                sc, jp, mp = asyncio.run(grade_interview(st, log_dir=tmp_path, session_id="fb"))
            self.assertEqual(call_count, 2)
            self.assertEqual(sc.metadata["grader_model"], "gemini-3.5-flash-lite")
            self.assertEqual(sc.quote_verification.verified_ratio, 1.0)
            self.assertTrue(jp.exists())
            self.assertTrue(mp.exists())
            self.assertTrue((tmp_path / "transcript_fb.jsonl").exists())

        with tempfile.TemporaryDirectory() as tmp:
            tp = save_transcript(st, log_dir=Path(tmp), session_id="onlytx")
            self.assertTrue(tp.exists())


class TestEvals(unittest.TestCase):
    def test_wer_and_keyword_recall(self) -> None:
        self.assertEqual(compute_wer("I used LoRA and FAISS.", "i used lora and faiss"), 0.0)
        self.assertAlmostEqual(compute_wer("I used LoRA and FAISS", "I used Laura and face"), 0.4, places=3)
        self.assertEqual(compute_keyword_recall(["LoRA", "FAISS"], "I used LoRA and FAISS"), 1.0)
        self.assertEqual(compute_keyword_recall(["LoRA", "FAISS"], "I used Laura and FAISS"), 0.5)

    def test_analyze_logs_aggregates_sessions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "session_a.jsonl").write_text(
                "\n".join(
                    [
                        json.dumps({"event": "eou", "ts": "2026-12-26T18:00:00+00:00", "eou_delay_ms": 500, "transcription_delay_ms": 400, "on_user_turn_completed_delay_ms": 2}),
                        json.dumps({"event": "llm", "ts": "2026-12-26T18:00:01+00:00", "ttft_ms": 300, "prompt_tokens": 500, "completion_tokens": 40, "cancelled": False}),
                        json.dumps({"event": "tts", "ts": "2026-12-26T18:00:20+00:00", "tts_ttfb_ms": 350, "tts_cancelled": False, "approx_e2e_ms": 1150}),
                    ]
                ),
                encoding="utf-8",
            )
            rep = analyze_logs(p)
            self.assertEqual(rep["session_count"], 1)
            self.assertEqual(rep["total_llm"], 1)
            md = render_markdown(rep)
            self.assertIn("1150.0 / 1150.0 ms", md)


if __name__ == "__main__":
    unittest.main()
