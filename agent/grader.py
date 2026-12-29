"""Post-interview evidence-grounded rubric scorecard grader for Voxora.

Uses Gemini (OpenAI-compatible endpoint) by default to grade the FULL verbatim
transcript stored in ``InterviewState.transcript``—keeping grading completely
separate from Groq's tight 8K TPM real-time budget.

Also deterministically verifies every quoted piece of evidence against the
candidate's actual transcript so hallucinated or misquoted evidence is flagged.
"""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from state import InterviewState, TranscriptTurn

logger = logging.getLogger("voxora.grader")

GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
GROQ_OPENAI_BASE_URL = "https://api.groq.com/openai/v1"

RUBRIC_KEYS: tuple[str, ...] = (
    "problem_framing_and_ml_intuition",
    "modeling_and_architecture_depth",
    "evaluation_and_rigor",
    "production_and_systems_thinking",
    "communication_and_clarity",
)


class RubricCriterion(BaseModel):
    """Single graded dimension grounded in verbatim candidate quotes."""

    name: str
    score: int = Field(ge=1, le=5)
    rationale: str
    evidence_quotes: list[str] = Field(default_factory=list)
    improvement_tip: str


class ScorecardDraft(BaseModel):
    """LLM-generated portion of the scorecard (no system metadata fields)."""

    overall_score: float = Field(ge=1.0, le=5.0)
    hire_signal: Literal["strong_hire", "hire", "lean_hire", "lean_no_hire", "no_hire"]
    summary: str
    criteria: list[RubricCriterion] = Field(min_length=1, max_length=5)
    top_strengths: list[str] = Field(default_factory=list)
    priority_gaps: list[str] = Field(default_factory=list)
    suggested_next_drill: str


class QuoteVerification(BaseModel):
    """Deterministic audit checking whether cited quotes exist in the transcript."""

    total_quotes: int
    verified_quotes: int
    verified_ratio: float
    unverified_quotes: list[str] = Field(default_factory=list)


class InterviewScorecard(BaseModel):
    """Persisted post-interview scorecard with quote audit and telemetry metadata."""

    overall_score: float
    hire_signal: str
    summary: str
    criteria: list[RubricCriterion]
    top_strengths: list[str]
    priority_gaps: list[str]
    suggested_next_drill: str
    quote_verification: QuoteVerification
    metadata: dict[str, Any]


GRADER_SYSTEM_PROMPT = """\
You are a calibrated senior AI/ML hiring committee evaluator.
Grade ONLY from the provided interview transcript. Never invent details the candidate did not say.
If a topic was not covered (e.g., short interview), score conservatively and note insufficient evidence in the rationale.

Score each of these 5 rubric dimensions from 1 (weak/missing) to 5 (exceptional staff-level):
1. problem_framing_and_ml_intuition
2. modeling_and_architecture_depth
3. evaluation_and_rigor
4. production_and_systems_thinking
5. communication_and_clarity

For EVERY criterion, copy 1-2 short EXACT verbatim quotes from CANDIDATE lines (no paraphrasing, no ellipses inside a quote) when evidence exists. If no candidate quote exists for a criterion, pass an empty list [].

Return ONLY valid JSON matching this exact schema (no markdown fences, no extra keys):
{
  "overall_score": 3.5,
  "hire_signal": "lean_hire",
  "summary": "2-3 sentence calibrated summary.",
  "criteria": [
    {
      "name": "problem_framing_and_ml_intuition",
      "score": 3,
      "rationale": "Specific reasoning anchored in what was said.",
      "evidence_quotes": ["exact quote from candidate"],
      "improvement_tip": "One concrete next action."
    }
  ],
  "top_strengths": ["..."],
  "priority_gaps": ["..."],
  "suggested_next_drill": "One targeted practice question or exercise."
}
Allowed hire_signal values: "strong_hire", "hire", "lean_hire", "lean_no_hire", "no_hire".
"""


def _normalize_text(text: str) -> str:
    lowered = text.lower()
    cleaned = re.sub(r"[^a-z0-9\s]", " ", lowered)
    return " ".join(cleaned.split())


def verify_quotes_against_transcript(
    criteria: list[RubricCriterion],
    transcript: list[TranscriptTurn],
) -> QuoteVerification:
    """Verify every cited quote appears inside normalized candidate speech."""
    candidate_corpus = _normalize_text(
        " ".join(t.text for t in transcript if t.role == "candidate")
    )
    total = 0
    verified = 0
    unverified: list[str] = []

    for criterion in criteria:
        for quote in criterion.evidence_quotes:
            norm_quote = _normalize_text(quote)
            if not norm_quote:
                continue
            total += 1
            if norm_quote in candidate_corpus:
                verified += 1
            else:
                unverified.append(f"[{criterion.name}] {quote}")

    ratio = round(verified / total, 3) if total > 0 else 1.0
    return QuoteVerification(
        total_quotes=total,
        verified_quotes=verified,
        verified_ratio=ratio,
        unverified_quotes=unverified,
    )


def extract_json_object(raw: str) -> dict[str, Any]:
    """Parse JSON safely, stripping optional markdown code fences or prose padding."""
    text = raw.strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise
        parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("Grader output must be a JSON object.")
    return parsed


def _select_grader_candidates() -> list[tuple[str, str, str, str]]:
    """Return ordered (provider, base_url, api_key, model) candidates for grading."""
    candidates: list[tuple[str, str, str, str]] = []
    seen: set[tuple[str, str]] = set()

    def _add(provider: str, base_url: str, key: str, model: str) -> None:
        m = model.strip()
        if not key or not m or (provider, m) in seen:
            return
        seen.add((provider, m))
        candidates.append((provider, base_url, key, m))

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        # Prefer gemini-3.5-flash-lite first (fast, 100% verified quotes in evals),
        # keeping gemini-3.8-flash as an automatic fallback when healthy.
        _add("gemini", GEMINI_OPENAI_BASE_URL, gemini_key, os.getenv("GEMINI_GRADER_MODEL", "") or "gemini-3.5-flash-lite")
        _add("gemini", GEMINI_OPENAI_BASE_URL, gemini_key, os.getenv("GEMINI_MODEL", "") or "gemini-3.8-flash")
        _add("gemini", GEMINI_OPENAI_BASE_URL, gemini_key, "gemini-3.8-flash")

    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if groq_key:
        _add("groq", GROQ_OPENAI_BASE_URL, groq_key, os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"))

    if not candidates:
        raise RuntimeError("Neither GEMINI_API_KEY nor GROQ_API_KEY is configured for grading.")
    return candidates


def save_transcript(
    state: InterviewState,
    *,
    log_dir: Path | None = None,
    session_id: str | None = None,
) -> Path:
    """Persist verbatim transcript JSONL independently so LLM failures never lose it."""
    out_dir = log_dir or (Path(__file__).resolve().parent / "logs")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = session_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    transcript_path = out_dir / f"transcript_{stamp}.jsonl"
    with transcript_path.open("w", encoding="utf-8") as f:
        for turn in state.transcript:
            f.write(json.dumps(turn.to_dict()) + "\n")
    return transcript_path


async def grade_interview(
    state: InterviewState,
    *,
    latency_summary: dict[str, Any] | None = None,
    log_dir: Path | None = None,
    session_id: str | None = None,
    timeout_s: float = 20.0,
) -> tuple[InterviewScorecard, Path, Path]:
    """Grade ``state.transcript`` with provider/model failover and write JSON + Markdown scorecards."""
    out_dir = log_dir or (Path(__file__).resolve().parent / "logs")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = session_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    # Save verbatim transcript BEFORE making network calls so it is never lost.
    save_transcript(state, log_dir=out_dir, session_id=stamp)

    candidates = _select_grader_candidates()
    transcript_text = state.format_transcript()
    resume_section = ""
    if state.resume_profile is not None and hasattr(state.resume_profile, "render_for_grader"):
        rendered = state.resume_profile.render_for_grader()
        if rendered:
            resume_section = (
                f"\nCANDIDATE RESUME CONTEXT (check whether claimed skills/metrics were "
                f"actually defended verbally — never treat resume claims as spoken evidence):\n"
                f"{rendered}\n"
            )
    user_prompt = (
        f"Target role: {state.role}\n"
        f"Phases completed: {' -> '.join(state.phase_history)}\n"
        f"Topics covered: {', '.join(state.topics_covered) or 'none logged'}\n"
        f"Project summary: {state.project_summary or 'not recorded'}\n"
        f"{resume_section}\n"
        f"FULL TRANSCRIPT:\n{transcript_text}\n"
    )

    last_error: Exception | None = None
    draft: ScorecardDraft | None = None
    used_provider = ""
    used_model = ""
    attempted: list[str] = []

    for provider, base_url, api_key, model in candidates:
        attempted.append(f"{provider}/{model}")
        client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout_s,
            max_retries=0,
        )
        try:
            resp = await client.chat.completions.create(
                model=model,
                temperature=0.2,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": GRADER_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
            )
            raw_content = resp.choices[0].message.content or ""
            draft = ScorecardDraft.model_validate(extract_json_object(raw_content))
            used_provider = provider
            used_model = model
            break
        except Exception as exc:
            last_error = exc
            logger.warning("Grader candidate %s/%s failed: %s: %s", provider, model, type(exc).__name__, exc)
        finally:
            await client.close()

    if draft is None:
        raise RuntimeError(f"All grader candidates failed ({', '.join(attempted)}): {last_error}")

    verification = verify_quotes_against_transcript(draft.criteria, state.transcript)

    metadata: dict[str, Any] = {
        "graded_at": datetime.now(timezone.utc).isoformat(),
        "grader_provider": used_provider,
        "grader_model": used_model,
        "grader_attempted": attempted,
        "interview": state.to_metadata_dict(),
        "latency_summary": latency_summary or {},
    }
    scorecard = InterviewScorecard(
        overall_score=draft.overall_score,
        hire_signal=draft.hire_signal,
        summary=draft.summary,
        criteria=draft.criteria,
        top_strengths=draft.top_strengths,
        priority_gaps=draft.priority_gaps,
        suggested_next_drill=draft.suggested_next_drill,
        quote_verification=verification,
        metadata=metadata,
    )

    json_path = out_dir / f"scorecard_{stamp}.json"
    md_path = out_dir / f"scorecard_{stamp}.md"

    json_path.write_text(scorecard.model_dump_json(indent=2), encoding="utf-8")
    md_path.write_text(render_scorecard_markdown(scorecard), encoding="utf-8")

    state.scorecard_saved = True
    state.scorecard_path = str(json_path)
    logger.info(
        "SCORECARD saved | score=%.2f/5 signal=%s grader=%s/%s quotes_verified=%d/%d (%.0f%%) -> %s",
        scorecard.overall_score,
        scorecard.hire_signal,
        used_provider,
        used_model,
        verification.verified_quotes,
        verification.total_quotes,
        verification.verified_ratio * 100,
        json_path,
    )
    return scorecard, json_path, md_path


def render_scorecard_markdown(scorecard: InterviewScorecard) -> str:
    """Format a human-readable Markdown interview report."""
    qv = scorecard.quote_verification
    lat = scorecard.metadata.get("latency_summary") or {}
    lines = [
        "# Voxora Interview Scorecard",
        "",
        f"- **Overall Score:** {scorecard.overall_score:.1f} / 5.0",
        f"- **Hire Signal:** `{scorecard.hire_signal}`",
        f"- **Grader:** `{scorecard.metadata.get('grader_provider')}/{scorecard.metadata.get('grader_model')}`",
        f"- **Quote Verification:** {qv.verified_quotes}/{qv.total_quotes} verified ({qv.verified_ratio * 100:.0f}%)",
        "",
        "## Summary",
        scorecard.summary,
        "",
        "## Rubric Breakdown",
        "",
    ]
    for c in scorecard.criteria:
        lines.append(f"### {c.name.replace('_', ' ').title()} — {c.score}/5")
        lines.append(f"- **Rationale:** {c.rationale}")
        if c.evidence_quotes:
            quotes = "; ".join(f'"{q}"' for q in c.evidence_quotes)
            lines.append(f"- **Evidence:** {quotes}")
        lines.append(f"- **Next step:** {c.improvement_tip}")
        lines.append("")

    if scorecard.top_strengths:
        lines.append("## Top Strengths")
        lines.extend(f"- {s}" for s in scorecard.top_strengths)
        lines.append("")
    if scorecard.priority_gaps:
        lines.append("## Priority Gaps")
        lines.extend(f"- {g}" for g in scorecard.priority_gaps)
        lines.append("")
    lines.append("## Suggested Next Drill")
    lines.append(scorecard.suggested_next_drill)
    lines.append("")

    if lat:
        lines.append("## Session Latency Summary")
        lines.append(f"- **LLM calls:** {lat.get('llm_calls')} (cancelled: {lat.get('llm_cancelled_calls')})")
        lines.append(
            f"- **LLM tokens:** {lat.get('llm_prompt_tokens_total')} prompt / "
            f"{lat.get('llm_completion_tokens_total')} completion"
        )
        for label, key in (
            ("EOU delay (ms)", "eou_ms"),
            ("Transcription delay (ms)", "transcription_ms"),
            ("LLM TTFT (ms)", "llm_ttft_ms"),
            ("TTS TTFB (ms)", "tts_ttfb_ms"),
            ("Approx. E2E (ms)", "approx_e2e_ms"),
        ):
            stats = lat.get(key) or {}
            lines.append(f"- **{label}:** p50={stats.get('p50')} | p95={stats.get('p95')}")
        lines.append("")

    if qv.unverified_quotes:
        lines.append("## Unverified Quotes (Audit)")
        lines.extend(f"- {uq}" for uq in qv.unverified_quotes)
        lines.append("")

    return "\n".join(lines)
