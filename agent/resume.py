"""Structured resume extraction & dynamic keyterm merging for Voxora.

Design choices:
- Reuses the Gemini -> Groq failover chain from ``grader.py`` (0 extra keys on Vercel).
- Short blurbs (< 120 chars) bypass the LLM entirely.
- In-memory SHA-256 cache avoids re-parsing the same resume across retries.
- Never logs raw resume text (counts only) for candidate privacy.
- Falls back gracefully to a compact raw snippet if all LLM candidates fail.
"""

from __future__ import annotations

import hashlib
import logging
from collections import OrderedDict
from typing import Any

from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from grader import _select_grader_candidates, extract_json_object

logger = logging.getLogger("voxora.resume")

_MAX_CACHE_ENTRIES = 64
_MIN_LLM_PARSE_CHARS = 120
_MAX_RESUME_INPUT_CHARS = 8000
_PROFILE_CACHE: OrderedDict[str, ResumeProfile] = OrderedDict()

RESUME_PARSER_SYSTEM_PROMPT = """\
You extract a compact, high-signal technical interview brief from a candidate's resume text.
Only include facts explicitly present in the text. Never invent companies, tools, or metrics.

Return ONLY valid JSON matching this exact schema (no markdown fences):
{
  "candidate_name": "First name only if clearly present, else empty string",
  "summary": "1-2 concise sentences summarizing their AI/ML profile",
  "skills": ["up to 12 concrete technical skills/frameworks"],
  "projects": [
    {
      "name": "Project name",
      "stack": "Key libraries/models/infra",
      "impact": "Claimed metric/outcome if stated, else empty string",
      "probe_question": "One sharp technical follow-up question probing a tradeoff, eval, or claim"
    }
  ],
  "experience_highlights": ["up to 3 short factual bullets"],
  "keyterms": ["up to 12 domain terms, libraries, or acronyms from the resume to boost STT"],
  "probe_topics": ["up to 4 specific topics or resume claims worth testing"]
}
Keep arrays concise (max 3 projects).
"""


class ResumeProject(BaseModel):
    """Single extracted project with an optional claimed metric and probe angle."""

    name: str
    stack: str = ""
    impact: str = ""
    probe_question: str = ""


class ResumeProfile(BaseModel):
    """Compact structured resume brief stored on ``InterviewState``."""

    candidate_name: str = ""
    summary: str = ""
    skills: list[str] = Field(default_factory=list)
    projects: list[ResumeProject] = Field(default_factory=list)
    experience_highlights: list[str] = Field(default_factory=list)
    keyterms: list[str] = Field(default_factory=list)
    probe_topics: list[str] = Field(default_factory=list)
    source: str = "fallback"  # "llm" | "blurb" | "fallback"

    def compact_summary_dict(self) -> dict[str, Any]:
        """Safe summary payload emitted over ``voxora.telemetry`` (no raw resume text)."""
        return {
            "candidate_name": self.candidate_name,
            "source": self.source,
            "project_names": [p.name for p in self.projects[:3]],
            "skills": self.skills[:10],
            "keyterms_added": self.keyterms[:12],
            "probe_topics": self.probe_topics[:4],
        }

    def render_for_phase(self, phase: str) -> str:
        """Render only the phase-relevant slice to protect Groq's 8K TPM budget."""
        lines: list[str] = []
        if self.candidate_name:
            lines.append(f"Candidate name: {self.candidate_name}")

        if phase == "icebreaker":
            if self.summary:
                lines.append(f"Resume summary: {self.summary[:240]}")
            if self.projects:
                names = ", ".join(
                    f"{p.name} ({p.stack})" if p.stack else p.name
                    for p in self.projects[:3]
                )
                lines.append(f"Resume projects: {names}")
        elif phase == "project_deep_dive":
            for p in self.projects[:3]:
                parts = [p.name]
                if p.stack:
                    parts.append(f"[{p.stack}]")
                if p.impact:
                    parts.append(f"claim: {p.impact}")
                if p.probe_question:
                    parts.append(f"probe: {p.probe_question}")
                lines.append("Resume project: " + " — ".join(parts))
            if self.experience_highlights:
                lines.append(
                    "Experience: " + " | ".join(self.experience_highlights[:2])
                )
            if not self.projects and self.summary:
                lines.append(f"Resume summary: {self.summary[:260]}")
        elif phase == "ml_fundamentals":
            if self.skills:
                lines.append(f"Resume skills: {', '.join(self.skills[:12])}")
            if self.probe_topics:
                lines.append(f"Target probe areas: {' | '.join(self.probe_topics[:4])}")
        elif phase == "wrap_up":
            if self.projects:
                lines.append(
                    "Resume projects referenced: "
                    + ", ".join(p.name for p in self.projects[:3])
                )
            if self.probe_topics:
                lines.append(
                    "Key claims/topics: " + " | ".join(self.probe_topics[:3])
                )
        return "\n".join(lines)

    def render_for_grader(self) -> str:
        """Compact factual snapshot passed into the post-interview rubric grader."""
        parts: list[str] = []
        if self.summary:
            parts.append(f"Summary: {self.summary}")
        if self.skills:
            parts.append(f"Claimed skills: {', '.join(self.skills[:12])}")
        for p in self.projects[:3]:
            desc = p.name
            if p.stack:
                desc += f" ({p.stack})"
            if p.impact:
                desc += f" — claimed impact: {p.impact}"
            parts.append(f"Project: {desc}")
        if self.experience_highlights:
            parts.append("Experience: " + "; ".join(self.experience_highlights[:3]))
        return "\n".join(parts)


def merge_keyterms(
    base_terms: list[str],
    extra_terms: list[str],
    *,
    max_total: int = 50,
) -> list[str]:
    """Merge resume-specific terms into base Deepgram keyterms with case-insensitive dedup."""
    merged: list[str] = []
    seen: set[str] = set()
    for term in [*extra_terms, *base_terms]:
        cleaned = " ".join(str(term).split()).strip()
        if not cleaned or len(cleaned) < 2 or len(cleaned) > 40:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        merged.append(cleaned)
        if len(merged) >= max_total:
            break
    return merged


def _cache_get(digest: str) -> ResumeProfile | None:
    profile = _PROFILE_CACHE.get(digest)
    if profile is not None:
        _PROFILE_CACHE.move_to_end(digest)
    return profile


def _cache_put(digest: str, profile: ResumeProfile) -> None:
    _PROFILE_CACHE[digest] = profile
    _PROFILE_CACHE.move_to_end(digest)
    while len(_PROFILE_CACHE) > _MAX_CACHE_ENTRIES:
        _PROFILE_CACHE.popitem(last=False)


def _normalize_profile_limits(raw: dict[str, Any]) -> ResumeProfile:
    projects_raw = raw.get("projects") if isinstance(raw.get("projects"), list) else []
    projects: list[ResumeProject] = []
    for item in projects_raw[:3]:
        if isinstance(item, dict) and str(item.get("name", "")).strip():
            projects.append(
                ResumeProject(
                    name=str(item.get("name", "")).strip()[:80],
                    stack=str(item.get("stack", "")).strip()[:120],
                    impact=str(item.get("impact", "")).strip()[:160],
                    probe_question=str(item.get("probe_question", "")).strip()[:200],
                )
            )
    return ResumeProfile(
        candidate_name=str(raw.get("candidate_name", "")).strip()[:40],
        summary=str(raw.get("summary", "")).strip()[:320],
        skills=[str(s).strip()[:40] for s in (raw.get("skills") or [])[:12] if str(s).strip()],
        projects=projects,
        experience_highlights=[
            str(x).strip()[:160]
            for x in (raw.get("experience_highlights") or [])[:3]
            if str(x).strip()
        ],
        keyterms=[str(k).strip()[:40] for k in (raw.get("keyterms") or [])[:12] if str(k).strip()],
        probe_topics=[
            str(t).strip()[:120] for t in (raw.get("probe_topics") or [])[:4] if str(t).strip()
        ],
        source="llm",
    )


async def parse_resume_text(raw_text: str, *, timeout_s: float = 12.0) -> ResumeProfile | None:
    """Structure resume text via Gemini -> Groq failover, or return a safe fallback."""
    cleaned = " ".join(raw_text.split())
    if not cleaned:
        return None

    capped = cleaned[:_MAX_RESUME_INPUT_CHARS]
    if len(capped) < _MIN_LLM_PARSE_CHARS:
        return ResumeProfile(summary=capped, source="blurb")

    digest = hashlib.sha256(capped.encode("utf-8")).hexdigest()
    cached = _cache_get(digest)
    if cached is not None:
        logger.info(
            "RESUME | cache hit (projects=%d skills=%d keyterms=%d)",
            len(cached.projects),
            len(cached.skills),
            len(cached.keyterms),
        )
        return cached

    try:
        candidates = _select_grader_candidates()
    except RuntimeError as exc:
        logger.warning("RESUME | no LLM credentials configured: %s", exc)
        return ResumeProfile(summary=capped[:400], source="fallback")

    for provider, base_url, api_key, model in candidates:
        client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout_s,
            max_retries=0,
        )
        try:
            resp = await client.chat.completions.create(
                model=model,
                temperature=0.1,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": RESUME_PARSER_SYSTEM_PROMPT},
                    {"role": "user", "content": f"RESUME TEXT:\n{capped}"},
                ],
            )
            raw_content = resp.choices[0].message.content or ""
            profile = _normalize_profile_limits(extract_json_object(raw_content))
            _cache_put(digest, profile)
            logger.info(
                "RESUME | parsed via %s/%s (projects=%d skills=%d keyterms=%d)",
                provider,
                model,
                len(profile.projects),
                len(profile.skills),
                len(profile.keyterms),
            )
            return profile
        except Exception as exc:
            logger.warning(
                "RESUME | candidate %s/%s failed: %s: %s",
                provider,
                model,
                type(exc).__name__,
                exc,
            )
        finally:
            await client.close()

    return ResumeProfile(summary=capped[:400], source="fallback")
