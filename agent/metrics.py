"""Per-turn Voice AI latency logging, JSONL telemetry export, and session summary.

Fixes Phase 1 issues:
- Subscribes via ``session.on("metrics_collected")`` so ``speech_id`` and
  ``cancelled`` flags stay accurate across EOU, LLM, and TTS metrics.
- Consumes-and-clears pending EOU delay when ``speech_id`` is missing so a new
  turn never reuses an earlier turn's stale EOU delay.
- Tracks cancelled/speculative LLM calls separately and computes p50/p95 stats.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("voxora.metrics")


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    sorted_vals = sorted(values)
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(sorted_vals[lo], 1)
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 1)


@dataclass
class TurnTrace:
    """Latency components correlated by speech_id for a single conversational turn."""

    speech_id: str
    eou_delay_ms: float | None = None
    transcription_delay_ms: float | None = None
    on_user_turn_completed_delay_ms: float | None = None
    llm_ttft_ms: float | None = None
    llm_duration_ms: float | None = None
    llm_prompt_tokens: int | None = None
    llm_completion_tokens: int | None = None
    llm_label: str | None = None
    llm_cancelled: bool = False
    tts_ttfb_ms: float | None = None
    tts_duration_s: float | None = None
    tts_cancelled: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def approx_e2e_ms(self) -> float | None:
        if self.eou_delay_ms is None or self.llm_ttft_ms is None or self.tts_ttfb_ms is None:
            return None
        return round(self.eou_delay_ms + self.llm_ttft_ms + self.tts_ttfb_ms, 1)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts": datetime.now(timezone.utc).isoformat(),
            "speech_id": self.speech_id,
            "eou_delay_ms": self.eou_delay_ms,
            "transcription_delay_ms": self.transcription_delay_ms,
            "on_user_turn_completed_delay_ms": self.on_user_turn_completed_delay_ms,
            "llm_ttft_ms": self.llm_ttft_ms,
            "llm_duration_ms": self.llm_duration_ms,
            "llm_prompt_tokens": self.llm_prompt_tokens,
            "llm_completion_tokens": self.llm_completion_tokens,
            "llm_label": self.llm_label,
            "llm_cancelled": self.llm_cancelled,
            "tts_ttfb_ms": self.tts_ttfb_ms,
            "tts_duration_s": self.tts_duration_s,
            "tts_cancelled": self.tts_cancelled,
            "approx_e2e_ms": self.approx_e2e_ms,
            **self.extra,
        }


class LatencyRecorder:
    """Collects LiveKit session metrics and persists per-turn JSONL + session summary."""

    def __init__(
        self,
        log_dir: Path | None = None,
        session_id: str | None = None,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        base_dir = log_dir or (Path(__file__).resolve().parent / "logs")
        base_dir.mkdir(parents=True, exist_ok=True)
        self.session_id = session_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.log_path = base_dir / f"session_{self.session_id}.jsonl"
        self._on_event = on_event

        self._turns: dict[str, TurnTrace] = {}
        self._pending_eou: tuple[str, float, float, float] | None = None
        self._unknown_seq = 0

        self.llm_calls = 0
        self.llm_cancelled_calls = 0
        self.llm_prompt_tokens_total = 0
        self.llm_completion_tokens_total = 0
        self.tts_calls = 0
        self.tts_cancelled_calls = 0
        self.stt_audio_s_total = 0.0
        self.fallback_events = 0
        self.interruptions = 0

        self._eou_samples: list[float] = []
        self._tx_samples: list[float] = []
        self._ttft_samples: list[float] = []
        self._ttfb_samples: list[float] = []
        self._e2e_samples: list[float] = []

    def _get_or_create(self, speech_id: str) -> TurnTrace:
        if speech_id not in self._turns:
            self._turns[speech_id] = TurnTrace(speech_id=speech_id)
        return self._turns[speech_id]

    def _resolve_turn_for_missing_speech_id(self) -> TurnTrace:
        if self._pending_eou is not None:
            sid, _, _, _ = self._pending_eou
            return self._get_or_create(sid)
        self._unknown_seq += 1
        return self._get_or_create(f"uncorrelated_{self._unknown_seq}")

    def _write_event(self, event_type: str, payload: dict[str, Any]) -> None:
        record = {"event": event_type, "ts": datetime.now(timezone.utc).isoformat(), **payload}
        try:
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
        except OSError as exc:
            logger.warning("Failed to write telemetry record: %s", exc)
        if self._on_event is not None:
            try:
                self._on_event(event_type, payload)
            except Exception as exc:
                logger.debug("on_event callback error: %s", exc)

    def record_metric(self, metric: Any) -> None:
        """Dispatch any LiveKit MetricsCollectedEvent.metrics object."""
        kind = getattr(metric, "type", None) or type(metric).__name__
        if kind in ("stt_metrics", "STTMetrics"):
            self.record_stt(metric)
        elif kind in ("eou_metrics", "EOUMetrics"):
            self.record_eou(metric)
        elif kind in ("llm_metrics", "LLMMetrics"):
            self.record_llm(metric)
        elif kind in ("tts_metrics", "TTSMetrics"):
            self.record_tts(metric)
        elif kind in ("interruption_metrics", "InterruptionMetrics"):
            num_int = int(getattr(metric, "num_interruptions", 0) or 0)
            num_bc = int(getattr(metric, "num_backchannels", 0) or 0)
            pred_ms = round((getattr(metric, "prediction_duration", 0.0) or 0.0) * 1000, 1)
            det_ms = round((getattr(metric, "detection_delay", 0.0) or 0.0) * 1000, 1)
            num_req = int(getattr(metric, "num_requests", 0) or 0)
            meta = getattr(metric, "metadata", None)
            self.interruptions += num_int
            self._write_event(
                "interruption",
                {
                    "num_interruptions": num_int,
                    "num_backchannels": num_bc,
                    "prediction_duration_ms": pred_ms,
                    "detection_delay_ms": det_ms,
                    "num_requests": num_req,
                    "model_name": getattr(meta, "model_name", None),
                },
            )
        elif kind in ("eot_inference_metrics", "EOTInferenceMetrics"):
            total_ms = round((getattr(metric, "total_duration", 0.0) or 0.0) * 1000, 1)
            det_ms = round((getattr(metric, "detection_delay", 0.0) or 0.0) * 1000, 1)
            pred_ms = round((getattr(metric, "prediction_duration", 0.0) or 0.0) * 1000, 1)
            num_req = int(getattr(metric, "num_requests", 0) or 0)
            meta = getattr(metric, "metadata", None)
            self._write_event(
                "eot_inference",
                {
                    "total_duration_ms": total_ms,
                    "detection_delay_ms": det_ms,
                    "prediction_duration_ms": pred_ms,
                    "num_requests": num_req,
                    "model_name": getattr(meta, "model_name", None),
                },
            )

    def record_fallback(self, event: object) -> None:
        self.fallback_events += 1
        logger.warning("LLM availability changed: %s", event)
        self._write_event("llm_availability_changed", {"detail": str(event)})

    def record_stt(self, metrics: Any) -> None:
        duration_s = round(getattr(metrics, "audio_duration", 0.0) or 0.0, 3)
        self.stt_audio_s_total += duration_s
        if duration_s > 0:
            logger.info("STT  | audio=%.2fs streamed=%s", duration_s, getattr(metrics, "streamed", None))
        self._write_event("stt", {"audio_duration_s": duration_s})

    def record_eou(self, metrics: Any) -> None:
        eou_ms = round((getattr(metrics, "end_of_utterance_delay", 0.0) or 0.0) * 1000, 1)
        tx_ms = round((getattr(metrics, "transcription_delay", 0.0) or 0.0) * 1000, 1)
        hook_ms = round((getattr(metrics, "on_user_turn_completed_delay", 0.0) or 0.0) * 1000, 1)
        speech_id = getattr(metrics, "speech_id", None) or f"eou_{len(self._eou_samples) + 1}"

        self._pending_eou = (speech_id, eou_ms, tx_ms, hook_ms)
        self._eou_samples.append(eou_ms)
        self._tx_samples.append(tx_ms)

        turn = self._get_or_create(speech_id)
        turn.eou_delay_ms = eou_ms
        turn.transcription_delay_ms = tx_ms
        turn.on_user_turn_completed_delay_ms = hook_ms
        logger.info(
            "EOU  | speech_id=%s eou=%.1fms tx=%.1fms hook=%.1fms",
            speech_id,
            eou_ms,
            tx_ms,
            hook_ms,
        )
        self._write_event(
            "eou",
            {
                "speech_id": speech_id,
                "eou_delay_ms": eou_ms,
                "transcription_delay_ms": tx_ms,
                "on_user_turn_completed_delay_ms": hook_ms,
            },
        )

    def record_llm(self, metrics: Any) -> None:
        ttft_ms = round((getattr(metrics, "ttft", 0.0) or 0.0) * 1000, 1)
        dur_ms = round((getattr(metrics, "duration", 0.0) or 0.0) * 1000, 1)
        prompt_tok = int(getattr(metrics, "prompt_tokens", 0) or 0)
        comp_tok = int(getattr(metrics, "completion_tokens", 0) or 0)
        cancelled = bool(getattr(metrics, "cancelled", False))
        label = getattr(metrics, "label", None)
        raw_sid = getattr(metrics, "speech_id", None)

        self.llm_calls += 1
        if cancelled:
            self.llm_cancelled_calls += 1
        else:
            self._ttft_samples.append(ttft_ms)
        self.llm_prompt_tokens_total += prompt_tok
        self.llm_completion_tokens_total += comp_tok

        if raw_sid:
            turn = self._get_or_create(raw_sid)
            if self._pending_eou and self._pending_eou[0] == raw_sid and turn.eou_delay_ms is None:
                _, eou_ms, tx_ms, hook_ms = self._pending_eou
                turn.eou_delay_ms = eou_ms
                turn.transcription_delay_ms = tx_ms
                turn.on_user_turn_completed_delay_ms = hook_ms
        elif cancelled:
            # Never let a speculative/cancelled call overwrite a live turn's TTFT.
            self._unknown_seq += 1
            turn = self._get_or_create(f"cancelled_llm_{self._unknown_seq}")
        else:
            turn = self._resolve_turn_for_missing_speech_id()

        if not (cancelled and turn.llm_ttft_ms is not None and not turn.llm_cancelled):
            turn.llm_ttft_ms = ttft_ms
            turn.llm_duration_ms = dur_ms
            turn.llm_prompt_tokens = prompt_tok
            turn.llm_completion_tokens = comp_tok
            turn.llm_label = label
            turn.llm_cancelled = cancelled

        logger.info(
            "LLM  | speech_id=%s ttft=%.1fms total=%.1fms tokens=%d/%d cancelled=%s label=%s",
            turn.speech_id,
            ttft_ms,
            dur_ms,
            prompt_tok,
            comp_tok,
            cancelled,
            label,
        )
        self._write_event(
            "llm",
            {
                "speech_id": turn.speech_id,
                "ttft_ms": ttft_ms,
                "duration_ms": dur_ms,
                "prompt_tokens": prompt_tok,
                "completion_tokens": comp_tok,
                "cancelled": cancelled,
                "label": label,
            },
        )

    def record_tts(self, metrics: Any) -> None:
        ttfb_ms = round((getattr(metrics, "ttfb", 0.0) or 0.0) * 1000, 1)
        dur_s = round(getattr(metrics, "audio_duration", 0.0) or 0.0, 3)
        cancelled = bool(getattr(metrics, "cancelled", False))
        raw_sid = getattr(metrics, "speech_id", None)

        self.tts_calls += 1
        if cancelled:
            self.tts_cancelled_calls += 1
        else:
            self._ttfb_samples.append(ttfb_ms)

        if raw_sid:
            turn = self._get_or_create(raw_sid)
            # Clear pending EOU if this finalized TTS turn consumed it.
            if self._pending_eou and self._pending_eou[0] == raw_sid and not cancelled:
                self._pending_eou = None
        elif cancelled:
            self._unknown_seq += 1
            turn = self._get_or_create(f"cancelled_tts_{self._unknown_seq}")
        else:
            turn = self._resolve_turn_for_missing_speech_id()
            # Consume-and-clear so the next turn never reuses stale EOU metrics.
            self._pending_eou = None

        if not (cancelled and turn.tts_ttfb_ms is not None and not turn.tts_cancelled):
            turn.tts_ttfb_ms = ttfb_ms
            turn.tts_duration_s = dur_s
            turn.tts_cancelled = cancelled

        e2e = turn.approx_e2e_ms
        if e2e is not None and not cancelled:
            self._e2e_samples.append(e2e)
        e2e_str = f"{e2e:.1f}ms" if e2e is not None else "n/a"
        logger.info(
            "TTS  | speech_id=%s ttfb=%.1fms audio=%.2fs cancelled=%s | approx_e2e=%s",
            turn.speech_id,
            ttfb_ms,
            dur_s,
            cancelled,
            e2e_str,
        )
        self._write_event("tts", turn.to_dict())

    def summary(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "llm_calls": self.llm_calls,
            "llm_cancelled_calls": self.llm_cancelled_calls,
            "llm_prompt_tokens_total": self.llm_prompt_tokens_total,
            "llm_completion_tokens_total": self.llm_completion_tokens_total,
            "tts_calls": self.tts_calls,
            "tts_cancelled_calls": self.tts_cancelled_calls,
            "stt_audio_s_total": round(self.stt_audio_s_total, 2),
            "fallback_events": self.fallback_events,
            "interruptions": self.interruptions,
            "eou_ms": {"p50": _percentile(self._eou_samples, 50), "p95": _percentile(self._eou_samples, 95)},
            "transcription_ms": {"p50": _percentile(self._tx_samples, 50), "p95": _percentile(self._tx_samples, 95)},
            "llm_ttft_ms": {"p50": _percentile(self._ttft_samples, 50), "p95": _percentile(self._ttft_samples, 95)},
            "tts_ttfb_ms": {"p50": _percentile(self._ttfb_samples, 50), "p95": _percentile(self._ttfb_samples, 95)},
            "approx_e2e_ms": {"p50": _percentile(self._e2e_samples, 50), "p95": _percentile(self._e2e_samples, 95)},
        }

    def write_summary(self) -> dict[str, Any]:
        data = self.summary()
        self._write_event("session_summary", data)
        logger.info("SUMMARY | %s", json.dumps(data))
        return data
