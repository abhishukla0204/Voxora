"""Deterministic multi-phase interview state machine for Voxora."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class InterviewPhase(str, Enum):
    """Sequential interview stages."""

    ICEBREAKER = "icebreaker"
    PROJECT_DEEP_DIVE = "project_deep_dive"
    ML_FUNDAMENTALS = "ml_fundamentals"
    WRAP_UP = "wrap_up"
    COMPLETED = "completed"


class Difficulty(str, Enum):
    """Adaptive technical depth level."""

    FOUNDATIONAL = "foundational"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


PHASE_ORDER: tuple[InterviewPhase, ...] = (
    InterviewPhase.ICEBREAKER,
    InterviewPhase.PROJECT_DEEP_DIVE,
    InterviewPhase.ML_FUNDAMENTALS,
    InterviewPhase.WRAP_UP,
    InterviewPhase.COMPLETED,
)

DIFFICULTY_ORDER: tuple[Difficulty, ...] = (
    Difficulty.FOUNDATIONAL,
    Difficulty.INTERMEDIATE,
    Difficulty.ADVANCED,
)

PHASE_TURN_BUDGETS: dict[InterviewPhase, tuple[int, int]] = {
    # (min_candidate_turns_before_advance, soft_max_candidate_turns)
    InterviewPhase.ICEBREAKER: (1, 2),
    InterviewPhase.PROJECT_DEEP_DIVE: (2, 4),
    InterviewPhase.ML_FUNDAMENTALS: (2, 4),
    InterviewPhase.WRAP_UP: (1, 2),
    InterviewPhase.COMPLETED: (0, 0),
}


def next_phase(phase: InterviewPhase) -> InterviewPhase:
    idx = PHASE_ORDER.index(phase)
    if idx + 1 >= len(PHASE_ORDER):
        return InterviewPhase.COMPLETED
    return PHASE_ORDER[idx + 1]


def can_transition(current: InterviewPhase, target: InterviewPhase) -> bool:
    """Only allow forward step-by-step transitions (or jumping straight to wrap_up/completed)."""
    if current == InterviewPhase.COMPLETED:
        return False
    if target == next_phase(current):
        return True
    if target in (InterviewPhase.WRAP_UP, InterviewPhase.COMPLETED):
        return True
    return False


@dataclass
class TranscriptTurn:
    """Single verbatim utterance stored independently of rolling LLM context."""

    role: str  # "candidate" | "interviewer"
    text: str
    phase: str
    ts: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, str]:
        return {
            "role": self.role,
            "text": self.text,
            "phase": self.phase,
            "ts": self.ts,
        }


@dataclass
class InterviewState:
    """Mutable session state stored in ``AgentSession.userdata``."""

    role: str = "AI/ML Engineer"
    focus_track: str = ""
    resume_context: str = ""
    resume_profile: Any | None = None
    phase: InterviewPhase = InterviewPhase.ICEBREAKER
    difficulty: Difficulty = Difficulty.INTERMEDIATE
    phase_history: list[str] = field(default_factory=lambda: [InterviewPhase.ICEBREAKER.value])
    turn_count_in_phase: int = 0
    total_candidate_turns: int = 0
    project_summary: str = ""
    topics_covered: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    rolling_summary: str = ""
    transcript: list[TranscriptTurn] = field(default_factory=list)
    started_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    ended_at: str | None = None
    scorecard_saved: bool = False
    scorecard_path: str | None = None

    def record_utterance(self, role: str, text: str) -> None:
        cleaned = " ".join(text.split())
        if not cleaned:
            return
        # Deduplicate immediate identical retry (e.g., hook + conversation_item_added).
        if (
            self.transcript
            and self.transcript[-1].role == role
            and self.transcript[-1].text == cleaned
        ):
            return
        self.transcript.append(
            TranscriptTurn(role=role, text=cleaned, phase=self.phase.value)
        )
        if role == "candidate":
            self.turn_count_in_phase += 1
            self.total_candidate_turns += 1

    def record_topic(self, topic: str, note: str = "") -> None:
        t = topic.strip()
        if t and t.lower() not in {x.lower() for x in self.topics_covered}:
            self.topics_covered.append(t)
        if note.strip():
            entry = f"[{self.phase.value}] {t}: {note.strip()}" if t else f"[{self.phase.value}] {note.strip()}"
            self.notes.append(entry[:240])
            # Keep notes compact so prompts never bloat.
            if len(self.notes) > 12:
                self.notes = self.notes[-12:]

    def set_project_summary(self, summary: str) -> None:
        cleaned = " ".join(summary.split())
        if cleaned:
            self.project_summary = cleaned[:400]

    def adjust_difficulty(self, direction: str) -> Difficulty:
        idx = DIFFICULTY_ORDER.index(self.difficulty)
        norm = direction.strip().lower()
        if norm in ("up", "harder", "increase"):
            idx = min(idx + 1, len(DIFFICULTY_ORDER) - 1)
        elif norm in ("down", "easier", "decrease"):
            idx = max(idx - 1, 0)
        self.difficulty = DIFFICULTY_ORDER[idx]
        return self.difficulty

    def can_advance_now(self, force: bool = False) -> bool:
        if self.phase == InterviewPhase.COMPLETED:
            return False
        if force:
            return True
        min_turns, _ = PHASE_TURN_BUDGETS[self.phase]
        return self.turn_count_in_phase >= min_turns

    def should_suggest_advance(self) -> bool:
        _, soft_max = PHASE_TURN_BUDGETS[self.phase]
        return soft_max > 0 and self.turn_count_in_phase >= soft_max

    def advance_phase(self, target: InterviewPhase | None = None, force: bool = False) -> InterviewPhase:
        dest = target or next_phase(self.phase)
        if not can_transition(self.phase, dest):
            raise ValueError(f"Invalid transition: {self.phase.value} -> {dest.value}")
        if not force and dest not in (InterviewPhase.WRAP_UP, InterviewPhase.COMPLETED):
            min_turns, _ = PHASE_TURN_BUDGETS[self.phase]
            if self.turn_count_in_phase < min_turns:
                raise ValueError(
                    f"Need at least {min_turns} candidate turn(s) in {self.phase.value} "
                    f"before advancing (have {self.turn_count_in_phase})."
                )
        self.phase = dest
        self.turn_count_in_phase = 0
        self.phase_history.append(dest.value)
        if dest == InterviewPhase.COMPLETED:
            self.ended_at = datetime.now(timezone.utc).isoformat()
        return self.phase

    def mark_completed(self) -> None:
        if self.phase != InterviewPhase.COMPLETED:
            self.phase = InterviewPhase.COMPLETED
            self.phase_history.append(InterviewPhase.COMPLETED.value)
        if self.ended_at is None:
            self.ended_at = datetime.now(timezone.utc).isoformat()

    def render_snapshot(self) -> str:
        _, soft_max = PHASE_TURN_BUDGETS[self.phase]
        lines = [
            f"Target role: {self.role}",
            f"Current phase: {self.phase.value} (turn {self.turn_count_in_phase}/{soft_max})",
            f"Difficulty: {self.difficulty.value}",
        ]
        if self.focus_track:
            lines.append(f"Focus track: {self.focus_track}")
        if self.resume_profile is not None and hasattr(self.resume_profile, "render_for_phase"):
            phase_resume = self.resume_profile.render_for_phase(self.phase.value)
            if phase_resume:
                lines.append(phase_resume)
        elif self.resume_context:
            lines.append(f"Candidate background: {self.resume_context[:350]}")
        if self.project_summary:
            lines.append(f"Project summary: {self.project_summary}")
        if self.topics_covered:
            lines.append(f"Topics covered: {', '.join(self.topics_covered)}")
        if self.notes:
            lines.append(f"Recent notes: {' | '.join(self.notes[-4:])}")
        if self.rolling_summary:
            lines.append(f"Earlier conversation memory: {self.rolling_summary}")
        if self.should_suggest_advance() and self.phase != InterviewPhase.WRAP_UP:
            lines.append(
                f"PACING: You have reached {self.turn_count_in_phase} candidate turns in "
                f"{self.phase.value}. After responding briefly, call advance_phase to move on."
            )
        return "\n".join(lines)

    def format_transcript(self) -> str:
        if not self.transcript:
            return "(empty transcript)"
        return "\n".join(
            f"[{i + 1}] ({t.phase}) {t.role.upper()}: {t.text}"
            for i, t in enumerate(self.transcript)
        )

    def to_metadata_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "phase_history": self.phase_history,
            "final_phase": self.phase.value,
            "final_difficulty": self.difficulty.value,
            "total_candidate_turns": self.total_candidate_turns,
            "topics_covered": self.topics_covered,
            "project_summary": self.project_summary,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
        }
