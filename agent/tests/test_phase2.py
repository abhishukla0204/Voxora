"""Offline unit tests for Voxora Phase 2 modules (no network or API keys required)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from grader import (
    ScorecardDraft,
    extract_json_object,
    render_scorecard_markdown,
    verify_quotes_against_transcript,
)
from memory import MEMORY_PREFIX, compact_into_summary, estimate_tokens, prune_chat_context
from metrics import LatencyRecorder
from state import Difficulty, InterviewPhase, InterviewState, TranscriptTurn


class TestInterviewState(unittest.TestCase):
    def test_phase_transitions_and_turn_gates(self) -> None:
        state = InterviewState()
        self.assertEqual(state.phase, InterviewPhase.ICEBREAKER)
        with self.assertRaises(ValueError):
            state.advance_phase(InterviewPhase.PROJECT_DEEP_DIVE)

        state.record_utterance("candidate", "I built a RAG pipeline with FAISS and reranking.")
        # Duplicate immediate retry should not double-count turns.
        state.record_utterance("candidate", "I built a RAG pipeline with FAISS and reranking.")
        self.assertEqual(state.total_candidate_turns, 1)

        new_phase = state.advance_phase()
        self.assertEqual(new_phase, InterviewPhase.PROJECT_DEEP_DIVE)
        self.assertEqual(state.turn_count_in_phase, 0)
        self.assertEqual(state.phase_history, ["icebreaker", "project_deep_dive"])

        # Can jump straight to wrap_up even before min turns if needed.
        state.advance_phase(InterviewPhase.WRAP_UP)
        self.assertEqual(state.phase, InterviewPhase.WRAP_UP)
        state.mark_completed()
        self.assertEqual(state.phase, InterviewPhase.COMPLETED)
        self.assertIsNotNone(state.ended_at)

    def test_difficulty_clamping(self) -> None:
        state = InterviewState(difficulty=Difficulty.INTERMEDIATE)
        self.assertEqual(state.adjust_difficulty("up"), Difficulty.ADVANCED)
        self.assertEqual(state.adjust_difficulty("up"), Difficulty.ADVANCED)
        self.assertEqual(state.adjust_difficulty("down"), Difficulty.INTERMEDIATE)
        self.assertEqual(state.adjust_difficulty("down"), Difficulty.FOUNDATIONAL)
        self.assertEqual(state.adjust_difficulty("down"), Difficulty.FOUNDATIONAL)


class TestRollingMemory(unittest.TestCase):
    def test_pruning_preserves_instructions_and_compacts_history(self) -> None:
        state = InterviewState()
        items = [
            {"type": "message", "role": "system", "content": "Base instructions."},
        ]
        for i in range(10):
            role = "user" if i % 2 == 0 else "assistant"
            items.append(
                SimpleNamespace(
                    type="message",
                    role=role,
                    content=f"Turn {i}: discussed LoRA fine-tuning, evaluation metrics, and latency {i}.",
                )
            )
        # Convert leading dict to SimpleNamespace for consistency.
        items[0] = SimpleNamespace(type="message", role="system", content="Base instructions.")

        # Test against real ChatContext-like object.
        class FakeCtx:
            def __init__(self, initial: list) -> None:
                self.items = initial

        ctx = FakeCtx(items)
        stats = prune_chat_context(ctx, state, keep_last_messages=4, max_prompt_tokens=200)
        self.assertGreater(stats["dropped"], 0)
        self.assertIn("Turn 0:", state.rolling_summary)
        self.assertEqual(ctx.items[0].content, "Base instructions.")
        self.assertTrue(ctx.items[1]["content"].startswith(MEMORY_PREFIX))
        # Oldest kept message must be conversational, never a dangling tool call.
        self.assertEqual(len(ctx.items), 2 + 4)

    def test_compaction_caps_length_and_avoids_orphaned_tools(self) -> None:
        dropped = [
            SimpleNamespace(type="message", role="user", content="x" * 300)
            for _ in range(8)
        ]
        summary = compact_into_summary("", dropped, max_chars=250)
        self.assertLessEqual(len(summary), 250)
        self.assertGreater(estimate_tokens("hello world"), 0)

        state = InterviewState()
        items = [
            SimpleNamespace(type="message", role="system", content="Sys"),
            SimpleNamespace(type="message", role="user", content="Q1"),
            SimpleNamespace(type="function_call", role="", content="call()"),
            SimpleNamespace(type="function_call_output", role="", content="ok"),
            SimpleNamespace(type="message", role="assistant", content="A1"),
            SimpleNamespace(type="message", role="user", content="Q2"),
        ]

        class FakeCtx:
            def __init__(self, initial: list) -> None:
                self.items = initial

        ctx = FakeCtx(items)
        prune_chat_context(ctx, state, keep_last_messages=4, max_prompt_tokens=500)
        # Orphaned function_call / function_call_output should be dropped cleanly.
        kept_types = [getattr(x, "type", x.get("type") if isinstance(x, dict) else None) for x in ctx.items]
        self.assertNotIn("function_call", kept_types)
        self.assertNotIn("function_call_output", kept_types)


class TestLatencyRecorder(unittest.TestCase):
    def test_speech_id_correlation_and_no_stale_eou_reuse(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rec = LatencyRecorder(log_dir=Path(tmp), session_id="test")

            rec.record_metric(
                SimpleNamespace(
                    type="eou_metrics",
                    speech_id="s1",
                    end_of_utterance_delay=0.50,
                    transcription_delay=0.45,
                    on_user_turn_completed_delay=0.01,
                )
            )
            rec.record_metric(
                SimpleNamespace(
                    type="llm_metrics",
                    speech_id="s1",
                    ttft=0.25,
                    duration=0.40,
                    prompt_tokens=300,
                    completion_tokens=40,
                    cancelled=False,
                    label="groq",
                )
            )
            # Speculative / cancelled call should be counted separately.
            rec.record_metric(
                SimpleNamespace(
                    type="llm_metrics",
                    speech_id=None,
                    ttft=0.35,
                    duration=0.38,
                    prompt_tokens=310,
                    completion_tokens=20,
                    cancelled=True,
                    label="groq",
                )
            )
            rec.record_metric(
                SimpleNamespace(
                    type="tts_metrics",
                    speech_id="s1",
                    ttfb=0.30,
                    audio_duration=3.2,
                    cancelled=False,
                )
            )

            # Second turn arrives WITHOUT EOU and WITHOUT speech_id: must NOT reuse s1's 500ms EOU.
            rec.record_metric(
                SimpleNamespace(
                    type="llm_metrics",
                    speech_id=None,
                    ttft=0.20,
                    duration=0.30,
                    prompt_tokens=280,
                    completion_tokens=35,
                    cancelled=False,
                    label="groq",
                )
            )
            rec.record_metric(
                SimpleNamespace(
                    type="tts_metrics",
                    speech_id=None,
                    ttfb=0.25,
                    audio_duration=2.1,
                    cancelled=False,
                )
            )

            summary = rec.write_summary()
            self.assertEqual(summary["llm_calls"], 3)
            self.assertEqual(summary["llm_cancelled_calls"], 1)
            self.assertEqual(summary["approx_e2e_ms"]["p50"], 1050.0)
            self.assertEqual(len(rec._e2e_samples), 1)


class TestGraderHelpers(unittest.TestCase):
    def test_extract_json_and_quote_verification(self) -> None:
        raw = """```json
        {
          "overall_score": 4.0,
          "hire_signal": "hire",
          "summary": "Strong evaluation rigor.",
          "criteria": [
            {
              "name": "evaluation_and_rigor",
              "score": 4,
              "rationale": "Tracked recall at k and latency.",
              "evidence_quotes": [
                "we tracked recall at ten and p95 latency",
                "totally fabricated quote never spoken"
              ],
              "improvement_tip": "Add ablation numbers."
            }
          ],
          "top_strengths": ["Clear metric design"],
          "priority_gaps": ["Limited failure analysis"],
          "suggested_next_drill": "Design an online A/B test."
        }
        ```"""
        draft = ScorecardDraft.model_validate(extract_json_object(raw))
        transcript = [
            TranscriptTurn(
                role="candidate",
                text="In production, we tracked Recall at Ten and p95 latency daily.",
                phase="project_deep_dive",
            )
        ]
        qv = verify_quotes_against_transcript(draft.criteria, transcript)
        self.assertEqual(qv.total_quotes, 2)
        self.assertEqual(qv.verified_quotes, 1)
        self.assertEqual(qv.verified_ratio, 0.5)
        self.assertEqual(len(qv.unverified_quotes), 1)

        from grader import InterviewScorecard

        sc = InterviewScorecard(
            overall_score=draft.overall_score,
            hire_signal=draft.hire_signal,
            summary=draft.summary,
            criteria=draft.criteria,
            top_strengths=draft.top_strengths,
            priority_gaps=draft.priority_gaps,
            suggested_next_drill=draft.suggested_next_drill,
            quote_verification=qv,
            metadata={"grader_provider": "gemini", "grader_model": "gemini-3.8-flash"},
        )
        md = render_scorecard_markdown(sc)
        self.assertIn("4.0 / 5.0", md)
        self.assertIn("1/2 verified", md)
        self.assertIn("Unverified Quotes", md)


if __name__ == "__main__":
    unittest.main()
