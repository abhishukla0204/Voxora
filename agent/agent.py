"""Phase 2 LiveKit voice worker for Voxora (AI/ML Engineer Mock Interviewer).

Features:
- Semantic turn detection via ``inference.TurnDetector`` (v1-mini locally in console,
  v1 on LiveKit Cloud) + adaptive interruption handling for thinking pauses.
- Preemptive generation OFF by default (``PREEMPTIVE_GENERATION=false``) to avoid
  burning Groq free-tier RPM/RPD limits on speculative interim calls.
- Deterministic multi-phase interview state machine via LiveKit Agent handoffs:
  Icebreaker -> Project Deep-Dive -> ML Fundamentals -> Wrap-Up.
- Zero-latency rolling context compaction in ``on_user_turn_completed`` to stay
  comfortably under Groq's 8K TPM cap while retaining the full transcript separately.
- Automatic Groq -> Gemini ``FallbackAdapter`` failover on errors/429s.
- Post-interview evidence-grounded rubric scorecard (JSON + Markdown) via Gemini,
  with deterministic quote verification against the verbatim transcript.
- Per-turn latency telemetry (fixed ``speech_id`` correlation + p50/p95 summary).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from livekit import agents
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    RunContext,
    TurnHandlingOptions,
    function_tool,
    inference,
    llm,
)
from livekit.plugins import deepgram, groq, openai, silero

from grader import GEMINI_OPENAI_BASE_URL, grade_interview
from memory import prune_chat_context
from metrics import LatencyRecorder
from prompts import DEFAULT_ML_KEYTERMS, build_phase_instructions
from resume import merge_keyterms, parse_resume_text
from state import Difficulty, InterviewPhase, InterviewState, next_phase
from telemetry import TelemetryPublisher

CONTROL_TOPIC = "voxora.control"

# Load .env.local first (LiveKit convention), then .env if present.
_AGENT_DIR = Path(__file__).resolve().parent
load_dotenv(_AGENT_DIR / ".env.local")
load_dotenv(_AGENT_DIR / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger("voxora")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


def _extract_message_text(msg: Any) -> str:
    content = getattr(msg, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
        return " ".join(parts)
    return str(content or "")


def _build_stt(extra_keyterms: list[str] | None = None) -> deepgram.STT:
    model = os.getenv("DEEPGRAM_STT_MODEL", "nova-3").strip()
    kwargs: dict[str, Any] = {"model": model, "language": "en-US"}
    if "nova-3" in model:
        kwargs["keyterm"] = merge_keyterms(
            DEFAULT_ML_KEYTERMS,
            extra_keyterms or [],
            max_total=50,
        )
    return deepgram.STT(**kwargs)


def _build_tts() -> deepgram.TTS:
    model = os.getenv("DEEPGRAM_TTS_MODEL", "aura-2-thalia-en").strip()
    return deepgram.TTS(model=model)


def _build_llm(recorder: LatencyRecorder) -> llm.LLM:
    groq_model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip()
    primary = groq.LLM(model=groq_model)

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not gemini_key:
        logger.info(
            "Using primary LLM only: Groq (%s). Set GEMINI_API_KEY to enable 429 fallback.",
            groq_model,
        )
        return primary

    gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    fallback = openai.LLM(
        base_url=GEMINI_OPENAI_BASE_URL,
        api_key=gemini_key,
        model=gemini_model,
    )
    logger.info("Using LLM FallbackAdapter: Groq (%s) -> Gemini (%s)", groq_model, gemini_model)
    adapter = llm.FallbackAdapter(
        llm=[primary, fallback],
        attempt_timeout=8.0,
        max_retry_per_llm=1,
        retry_interval=15.0,
    )

    @adapter.on("llm_availability_changed")
    def _on_availability(event: object) -> None:
        recorder.record_fallback(event)

    return adapter


def _build_turn_handling() -> TurnHandlingOptions:
    mode = os.getenv("TURN_DETECTION", "semantic").strip().lower()
    turn_detector: Any
    if mode == "vad":
        turn_detector = "vad"
        logger.info("Turn detection: VAD-only mode")
    else:
        turn_detector = inference.TurnDetector(local_fallback=True)
        logger.info("Turn detection: semantic inference.TurnDetector (local_fallback=True)")

    preemptive = _env_bool("PREEMPTIVE_GENERATION", False)
    min_delay = _env_float("MIN_ENDPOINTING_DELAY", 0.6)
    max_delay = _env_float("MAX_ENDPOINTING_DELAY", 3.5)
    logger.info(
        "Turn config | preemptive_generation=%s endpointing=%.2f..%.2fs interruption=adaptive",
        preemptive,
        min_delay,
        max_delay,
    )

    return TurnHandlingOptions(
        turn_detection=turn_detector,
        endpointing={
            "mode": "fixed",
            "min_delay": min_delay,
            "max_delay": max_delay,
        },
        interruption={
            "enabled": True,
            "mode": "adaptive",
            "min_duration": 0.5,
            "resume_false_interruption": True,
            "false_interruption_timeout": 2.0,
        },
        preemptive_generation={
            "enabled": preemptive,
            "preemptive_tts": False,
        },
    )


async def _finalize_session(
    state: InterviewState,
    recorder: LatencyRecorder,
    *,
    run_grader: bool,
    publisher: TelemetryPublisher | None = None,
) -> dict[str, Any] | None:
    """Idempotently emit telemetry summary and optionally grade the transcript."""
    if getattr(state, "_summary_written", False):
        return None
    setattr(state, "_summary_written", True)

    state.mark_completed()
    summary = recorder.write_summary()
    if publisher is not None:
        publisher.emit("session_summary", {"summary": summary})

    if not run_grader or state.scorecard_saved or state.total_candidate_turns < 1:
        if state.total_candidate_turns < 1:
            logger.info("Skipping scorecard grading (no candidate turns recorded).")
        return summary

    try:
        scorecard, json_path, md_path = await grade_interview(
            state,
            latency_summary=summary,
            session_id=recorder.session_id,
        )
        if publisher is not None:
            publisher.emit("scorecard_ready", {"scorecard": scorecard.model_dump()})
        print("\n" + "=" * 60)
        print(f"VOXORA SCORECARD | {scorecard.overall_score:.1f}/5.0 ({scorecard.hire_signal})")
        print(
            f"Quotes verified: {scorecard.quote_verification.verified_quotes}/"
            f"{scorecard.quote_verification.total_quotes} "
            f"({scorecard.quote_verification.verified_ratio * 100:.0f}%)"
        )
        print(f"Summary: {scorecard.summary}")
        print(f"Saved JSON: {json_path}")
        print(f"Saved MD:   {md_path}")
        print("=" * 60 + "\n")
    except Exception as exc:
        logger.exception("Scorecard grading failed: %s", exc)
    return summary


def _make_phase_agent(
    phase: InterviewPhase,
    state: InterviewState,
    recorder: LatencyRecorder,
    chat_ctx: llm.ChatContext | None = None,
    publisher: TelemetryPublisher | None = None,
) -> BaseInterviewerAgent:
    cls_map: dict[InterviewPhase, type[BaseInterviewerAgent]] = {
        InterviewPhase.ICEBREAKER: IcebreakerAgent,
        InterviewPhase.PROJECT_DEEP_DIVE: ProjectDeepDiveAgent,
        InterviewPhase.ML_FUNDAMENTALS: MLFundamentalsAgent,
        InterviewPhase.WRAP_UP: WrapUpAgent,
    }
    agent_cls = cls_map.get(phase, WrapUpAgent)
    return agent_cls(state=state, recorder=recorder, chat_ctx=chat_ctx, publisher=publisher)


class BaseInterviewerAgent(Agent):
    """Shared lifecycle, rolling memory pruning, and tools across interview phases."""

    phase: InterviewPhase = InterviewPhase.ICEBREAKER

    def __init__(
        self,
        *,
        state: InterviewState,
        recorder: LatencyRecorder,
        chat_ctx: llm.ChatContext | None = None,
        publisher: TelemetryPublisher | None = None,
    ) -> None:
        self.state = state
        self.recorder = recorder
        self.publisher = publisher
        self._keep_last_messages = _env_int("KEEP_LAST_MESSAGES", 8)
        self._max_prompt_tokens = _env_int("MAX_PROMPT_TOKENS", 2200)
        super().__init__(
            instructions=build_phase_instructions(state),
            chat_ctx=chat_ctx,
        )

    async def on_user_turn_completed(
        self,
        turn_ctx: llm.ChatContext,
        new_message: llm.ChatMessage,
    ) -> None:
        candidate_text = _extract_message_text(new_message)
        if candidate_text.strip():
            self.state.record_utterance("candidate", candidate_text)

        stats = prune_chat_context(
            turn_ctx,
            self.state,
            keep_last_messages=self._keep_last_messages,
            max_prompt_tokens=self._max_prompt_tokens,
        )
        if stats["dropped"] > 0:
            logger.info(
                "MEMORY | phase=%s dropped=%d tokens=%d->%d",
                self.state.phase.value,
                stats["dropped"],
                stats["before_tokens"],
                stats["after_tokens"],
            )

        await self.update_instructions(build_phase_instructions(self.state))

    @function_tool()
    async def record_topic_covered(
        self,
        context: RunContext,
        topic: str,
        note: str = "",
    ) -> str:
        """Log a technical sub-topic covered and a concise observation about the answer."""
        self.state.record_topic(topic, note)
        logger.info("TOPIC | phase=%s topic=%r note=%r", self.state.phase.value, topic, note)
        return f"Recorded topic '{topic}'."

    @function_tool()
    async def adjust_difficulty(
        self,
        context: RunContext,
        direction: str,
        reason: str = "",
    ) -> str:
        """Adjust interview depth: direction must be 'up' or 'down'."""
        new_level = self.state.adjust_difficulty(direction)
        logger.info("DIFFICULTY | -> %s (reason=%r)", new_level.value, reason)
        if self.publisher is not None:
            self.publisher.emit("difficulty_changed", {"difficulty": new_level.value, "reason": reason})
        await self.update_instructions(build_phase_instructions(self.state))
        return f"Difficulty set to {new_level.value}."

    @function_tool()
    async def advance_phase(
        self,
        context: RunContext,
        reason: str = "",
    ) -> Agent | str:
        """Transition cleanly to the next interview phase once the current phase goal is met."""
        target = next_phase(self.state.phase)
        if target == InterviewPhase.COMPLETED:
            return "Already in wrap-up; call finish_interview after closing remarks."
        try:
            new_phase = self.state.advance_phase(target)
        except ValueError as exc:
            logger.info("PHASE_GATE | blocked transition: %s", exc)
            return str(exc)

        logger.info("PHASE | -> %s (reason=%r)", new_phase.value, reason)
        if self.publisher is not None:
            self.publisher.emit("phase_changed", {"phase": new_phase.value, "reason": reason})
        return _make_phase_agent(
            new_phase,
            state=self.state,
            recorder=self.recorder,
            chat_ctx=self.chat_ctx,
            publisher=self.publisher,
        )


class IcebreakerAgent(BaseInterviewerAgent):
    phase = InterviewPhase.ICEBREAKER

    async def on_enter(self) -> None:
        profile = self.state.resume_profile
        if profile is not None and getattr(profile, "projects", None):
            top = profile.projects[0]
            name_hint = (
                f"Greet {profile.candidate_name} warmly by name"
                if profile.candidate_name
                else "Greet the candidate warmly"
            )
            prompt = (
                f"{name_hint} in one short sentence, mention you are Voxora running an "
                f"AI/ML mock interview tailored to their resume, and ask them to briefly "
                f"walk through their '{top.name}' project."
            )
        else:
            prompt = (
                "Greet the candidate warmly in one short sentence, mention you are Voxora "
                "running an AI/ML engineering mock interview, and ask them to briefly describe "
                "one ML or AI project they built and are proud of."
            )
        await self.session.generate_reply(instructions=prompt)

    @function_tool()
    async def record_project_summary(self, context: RunContext, summary: str) -> str:
        """Save a concise 1-2 sentence summary of the candidate's chosen ML/AI project."""
        self.state.set_project_summary(summary)
        logger.info("PROJECT | summary=%r", self.state.project_summary)
        return "Project summary saved."


class ProjectDeepDiveAgent(BaseInterviewerAgent):
    phase = InterviewPhase.PROJECT_DEEP_DIVE

    async def on_enter(self) -> None:
        await self.session.generate_reply(
            instructions=(
                "Acknowledge one concrete detail from their project in one short clause, "
                "then ask your first deep-dive question about architecture choices, data quality/leakage, "
                "or evaluation metrics."
            )
        )

    @function_tool()
    async def record_project_summary(self, context: RunContext, summary: str) -> str:
        """Update the concise summary of the candidate's project if new details emerge."""
        self.state.set_project_summary(summary)
        logger.info("PROJECT | updated=%r", self.state.project_summary)
        return "Project summary updated."


class MLFundamentalsAgent(BaseInterviewerAgent):
    phase = InterviewPhase.ML_FUNDAMENTALS

    async def on_enter(self) -> None:
        await self.session.generate_reply(
            instructions=(
                "Transition smoothly to broader AI/ML fundamentals in one brief sentence "
                "and ask one sharp question calibrated to the current difficulty level "
                "(avoid repeating topics already covered)."
            )
        )


class WrapUpAgent(BaseInterviewerAgent):
    phase = InterviewPhase.WRAP_UP

    async def on_enter(self) -> None:
        await self.session.generate_reply(
            instructions=(
                "Wrap up the interview warmly in 2-3 short spoken sentences: share one concrete "
                "strength backed by what the candidate actually said, one specific area to tighten, "
                "and let them know their evidence-based scorecard is being saved. Then call finish_interview."
            )
        )

    @function_tool()
    async def finish_interview(self, context: RunContext, closing_note: str = "") -> str:
        """Complete the interview and generate the evidence-grounded scorecard."""
        logger.info("FINISH | closing_note=%r", closing_note)
        await _finalize_session(self.state, self.recorder, run_grader=True, publisher=self.publisher)
        return "Interview finished and scorecard saved."


def _attach_session_observers(
    session: AgentSession,
    state: InterviewState,
    recorder: LatencyRecorder,
    publisher: TelemetryPublisher | None = None,
) -> None:
    """Attach single authoritative metrics + transcript observers on AgentSession."""

    @session.on("metrics_collected")
    def _on_metrics(event: Any) -> None:
        metric = getattr(event, "metrics", None)
        if metric is not None:
            recorder.record_metric(metric)

    @session.on("conversation_item_added")
    def _on_item_added(event: Any) -> None:
        item = getattr(event, "item", None)
        if item is None or getattr(item, "type", None) != "message":
            return
        role = getattr(item, "role", None)
        text = _extract_message_text(item)
        if role == "assistant":
            state.record_utterance("interviewer", text)
            if publisher is not None and text.strip():
                publisher.emit("transcript_turn", {"role": "interviewer", "text": text, "phase": state.phase.value})
        elif role == "user":
            state.record_utterance("candidate", text)
            if publisher is not None and text.strip():
                publisher.emit("transcript_turn", {"role": "candidate", "text": text, "phase": state.phase.value})


def _parse_dispatch_metadata(ctx: agents.JobContext) -> dict[str, str]:
    """Read optional role/focus/difficulty/resume metadata from dispatch or room."""
    raw = (getattr(ctx.job, "metadata", "") or "").strip() or (
        getattr(ctx.room, "metadata", "") or ""
    ).strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {str(k): str(v) for k, v in parsed.items() if v is not None}
    except json.JSONDecodeError:
        logger.warning("Ignoring non-JSON dispatch metadata: %r", raw[:120])
    return {}


server = AgentServer()
_AGENT_NAME = os.getenv("LIVEKIT_AGENT_NAME", "voxora").strip()


@server.rtc_session(agent_name=_AGENT_NAME)
async def entrypoint(ctx: agents.JobContext) -> None:
    ctx.log_context_fields = {"room": ctx.room.name}
    meta = _parse_dispatch_metadata(ctx)
    role = meta.get("role") or os.getenv("TARGET_ROLE", "AI/ML Engineer").strip()
    focus_track = meta.get("focus", "").strip()
    raw_resume = (meta.get("resume_text") or meta.get("resume_summary") or "").strip()
    raw_diff = meta.get("difficulty", "").strip().lower()
    difficulty = (
        Difficulty(raw_diff)
        if raw_diff in {d.value for d in Difficulty}
        else Difficulty.INTERMEDIATE
    )

    resume_profile = await parse_resume_text(raw_resume) if raw_resume else None
    resume_context = resume_profile.summary if resume_profile else ""
    extra_keyterms = resume_profile.keyterms if resume_profile else None

    publisher = TelemetryPublisher(ctx.room)
    recorder = LatencyRecorder(
        on_event=lambda evt_type, payload: publisher.emit(evt_type, payload)
        if evt_type in ("eou", "llm", "tts", "interruption", "llm_availability_changed")
        else None
    )
    state = InterviewState(
        role=role,
        focus_track=focus_track,
        resume_context=resume_context,
        resume_profile=resume_profile,
        difficulty=difficulty,
    )
    logger.info(
        "Starting Voxora | agent=%s room=%s role=%s focus=%r difficulty=%s resume=%s extra_keyterms=%d telemetry=%s",
        _AGENT_NAME,
        ctx.room.name,
        state.role,
        state.focus_track,
        state.difficulty.value,
        resume_profile.source if resume_profile else "none",
        len(extra_keyterms or []),
        recorder.log_path,
    )

    session = AgentSession(
        userdata=state,
        vad=silero.VAD.load(),
        stt=_build_stt(extra_keyterms=extra_keyterms),
        llm=_build_llm(recorder),
        tts=_build_tts(),
        turn_handling=_build_turn_handling(),
    )
    _attach_session_observers(session, state, recorder, publisher=publisher)

    control_tasks: set[asyncio.Task[Any]] = set()

    @ctx.room.on("data_received")
    def _on_data_received(packet: Any) -> None:
        if getattr(packet, "topic", None) != CONTROL_TOPIC:
            return
        try:
            payload = json.loads(packet.data.decode("utf-8"))
        except Exception:
            return
        if payload.get("type") == "end_interview":
            logger.info("CONTROL | Received end_interview request from client.")
            publisher.emit("grading_started", {"phase": state.phase.value})
            task = asyncio.create_task(
                _finalize_session(state, recorder, run_grader=True, publisher=publisher)
            )
            control_tasks.add(task)
            task.add_done_callback(control_tasks.discard)

    grade_on_shutdown = _env_bool("GRADE_ON_SHUTDOWN", True)

    async def _on_shutdown() -> None:
        await _finalize_session(state, recorder, run_grader=grade_on_shutdown, publisher=publisher)

    ctx.add_shutdown_callback(_on_shutdown)

    await session.start(
        room=ctx.room,
        agent=IcebreakerAgent(state=state, recorder=recorder, publisher=publisher),
    )
    publisher.emit(
        "phase_changed",
        {
            "phase": state.phase.value,
            "role": state.role,
            "focus": state.focus_track,
            "difficulty": state.difficulty.value,
        },
    )
    if resume_profile is not None:
        publisher.emit("resume_parsed", resume_profile.compact_summary_dict())


if __name__ == "__main__":
    agents.cli.run_app(server)
