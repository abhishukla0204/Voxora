"""Offline unit tests for Voxora resume parsing, caching, failover, and keyterms."""

from __future__ import annotations

import asyncio
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

AGENT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AGENT_DIR))

import resume  # noqa: E402
from state import InterviewPhase, InterviewState  # noqa: E402


class TestResumeParsing(unittest.TestCase):
    def setUp(self) -> None:
        resume._PROFILE_CACHE.clear()

    def test_short_blurb_bypasses_llm(self) -> None:
        with patch("resume._select_grader_candidates") as mock_cand:
            profile = asyncio.run(
                resume.parse_resume_text("Built a hybrid BM25 + FAISS RAG assistant.")
            )
            mock_cand.assert_not_called()
        assert profile is not None
        self.assertEqual(profile.source, "blurb")
        self.assertIn("BM25", profile.summary)

    def test_llm_parse_failover_and_sha256_cache(self) -> None:
        long_text = (
            "Abhinav Shukla - AI/ML Engineer. Built Voxora using LiveKit, Deepgram Nova-3, "
            "Groq, and Gemini with 1.39s p50 E2E latency and 100 percent quote verification. "
            "Built LensRAG using pgvector, BM25 RRF, and LangGraph across PDFs and charts."
        )
        payload = json.dumps(
            {
                "candidate_name": "Abhinav",
                "summary": "AI/ML Engineer focused on voice agents and multimodal RAG.",
                "skills": ["LiveKit", "Deepgram", "pgvector", "LangGraph"],
                "projects": [
                    {
                        "name": "Voxora",
                        "stack": "LiveKit, Deepgram, Groq",
                        "impact": "1.39s p50 E2E latency",
                        "probe_question": "Where is most of the 1.39s spent?",
                    }
                ],
                "experience_highlights": ["Deployed real-time voice agent on ap-south"],
                "keyterms": ["Voxora", "LensRAG", "pgvector"],
                "probe_topics": ["EOU vs TTFT breakdown"],
            }
        )
        calls = 0

        class FakeCompletions:
            async def create(self, **kwargs):
                nonlocal calls
                calls += 1
                if calls == 1:
                    raise RuntimeError("503 overloaded")
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content=payload))]
                )

        class FakeClient:
            def __init__(self, **kwargs) -> None:
                self.chat = SimpleNamespace(completions=FakeCompletions())

            async def close(self) -> None:
                return None

        env_patch = {
            "GEMINI_API_KEY": "fake-key",
            "GEMINI_GRADER_MODEL": "gemini-3.5-flash-lite",
            "GEMINI_MODEL": "gemini-3.8-flash",
            "GROQ_API_KEY": "",
        }
        with patch.dict("os.environ", env_patch, clear=False), patch(
            "resume.AsyncOpenAI", FakeClient
        ):
            p1 = asyncio.run(resume.parse_resume_text(long_text))
            p2 = asyncio.run(resume.parse_resume_text(long_text))

        self.assertEqual(calls, 2)  # 1 failed + 1 fallback; 2nd parse hit cache!
        assert p1 is not None and p2 is not None
        self.assertEqual(p1.candidate_name, "Abhinav")
        self.assertEqual(p1.projects[0].name, "Voxora")
        self.assertIn("LensRAG", p2.keyterms)

        # Verify phase-sliced prompt injection stays compact.
        st = InterviewState(resume_profile=p1)
        st.phase = InterviewPhase.PROJECT_DEEP_DIVE
        snap = st.render_snapshot()
        self.assertIn("Voxora", snap)
        self.assertIn("1.39s p50 E2E latency", snap)

        st.phase = InterviewPhase.ML_FUNDAMENTALS
        fund_snap = st.render_snapshot()
        self.assertIn("pgvector", fund_snap)
        self.assertIn("EOU vs TTFT breakdown", fund_snap)

    def test_merge_keyterms_dedups_and_caps(self) -> None:
        merged = resume.merge_keyterms(
            ["PyTorch", "FAISS", "RAG"],
            ["pytorch", "LensRAG", "SUMO", "DQN"],
            max_total=5,
        )
        self.assertEqual(merged, ["pytorch", "LensRAG", "SUMO", "DQN", "FAISS"])


if __name__ == "__main__":
    unittest.main()
