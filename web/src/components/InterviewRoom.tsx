"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  BarVisualizer,
  LiveKitRoom,
  RoomAudioRenderer,
  useDataChannel,
  useLocalParticipant,
  useVoiceAssistant,
} from "@livekit/components-react";
import {
  Activity,
  Loader2,
  Mic,
  MicOff,
  PhoneOff,
} from "lucide-react";
import {
  Difficulty,
  InterviewPhase,
  InterviewScorecard,
  LatencySummary,
  PHASE_STEPS,
  ParsedResumeInfo,
  TelemetryEventLog,
  TranscriptEntry,
  TurnLatency,
} from "@/lib/types";
import { TelemetryDrawer } from "./TelemetryDrawer";

interface InterviewRoomProps {
  serverUrl: string;
  token: string;
  trackLabel: string;
  initialDifficulty: Difficulty;
  onComplete: (result: {
    scorecard: InterviewScorecard | null;
    transcript: TranscriptEntry[];
    latencySummary: LatencySummary | null;
  }) => void;
}

export function InterviewRoom({
  serverUrl,
  token,
  trackLabel,
  initialDifficulty,
  onComplete,
}: InterviewRoomProps) {
  const finishedRef = useRef(false);

  const finishOnce = useCallback(
    (payload: {
      scorecard: InterviewScorecard | null;
      transcript: TranscriptEntry[];
      latencySummary: LatencySummary | null;
    }) => {
      if (finishedRef.current) return;
      finishedRef.current = true;
      onComplete(payload);
    },
    [onComplete],
  );

  return (
    <LiveKitRoom
      serverUrl={serverUrl}
      token={token}
      connect={true}
      audio={true}
      video={false}
      onDisconnected={() =>
        finishOnce({ scorecard: null, transcript: [], latencySummary: null })
      }
      className="h-screen w-screen overflow-hidden bg-[#090b0f]"
    >
      <RoomAudioRenderer />
      <InterviewStage
        trackLabel={trackLabel}
        initialDifficulty={initialDifficulty}
        onFinish={finishOnce}
      />
    </LiveKitRoom>
  );
}

function InterviewStage({
  trackLabel,
  initialDifficulty,
  onFinish,
}: {
  trackLabel: string;
  initialDifficulty: Difficulty;
  onFinish: (result: {
    scorecard: InterviewScorecard | null;
    transcript: TranscriptEntry[];
    latencySummary: LatencySummary | null;
  }) => void;
}) {
  const { state: agentState, audioTrack } = useVoiceAssistant();
  const { localParticipant } = useLocalParticipant();

  const [drawerOpen, setDrawerOpen] = useState(true);
  const [phase, setPhase] = useState<InterviewPhase>("icebreaker");
  const [difficulty, setDifficulty] = useState<string>(initialDifficulty);
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([]);
  const [turns, setTurns] = useState<TurnLatency[]>([]);
  const [events, setEvents] = useState<TelemetryEventLog[]>([]);
  const [llmCalls, setLlmCalls] = useState(0);
  const [llmCancelled, setLlmCancelled] = useState(0);
  const [interruptions, setInterruptions] = useState(0);
  const [fallbacks, setFallbacks] = useState(0);
  const [resumeInfo, setResumeInfo] = useState<ParsedResumeInfo | null>(null);
  const [isGrading, setIsGrading] = useState(false);

  const summaryRef = useRef<LatencySummary | null>(null);
  const transcriptRef = useRef<TranscriptEntry[]>([]);
  const endTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    transcriptRef.current = transcript;
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [transcript]);

  useEffect(() => {
    return () => {
      if (endTimerRef.current) clearTimeout(endTimerRef.current);
    };
  }, []);

  const pushEvent = useCallback(
    (type: string, summary: string, tone: TelemetryEventLog["tone"] = "neutral") => {
      setEvents((prev) => [
        ...prev.slice(-39),
        {
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
          ts: new Date().toISOString(),
          type,
          summary,
          tone,
        },
      ]);
    },
    [],
  );

  const upsertTurn = useCallback(
    (speechId: string, updater: (cur: TurnLatency) => TurnLatency) => {
      setTurns((prev) => {
        const idx = prev.findIndex((t) => t.speechId === speechId);
        if (idx === -1) {
          const base: TurnLatency = {
            speechId,
            ts: new Date().toISOString(),
            eouDelayMs: null,
            transcriptionDelayMs: null,
            hookDelayMs: null,
            llmTtftMs: null,
            llmDurationMs: null,
            promptTokens: null,
            completionTokens: null,
            llmLabel: null,
            llmCancelled: false,
            ttsTtfbMs: null,
            ttsDurationS: null,
            ttsCancelled: false,
            approxE2eMs: null,
          };
          return [...prev, updater(base)];
        }
        const next = [...prev];
        next[idx] = updater(next[idx]);
        return next;
      });
    },
    [],
  );

  useDataChannel("voxora.telemetry", (msg) => {
    try {
      const data = JSON.parse(new TextDecoder().decode(msg.payload)) as Record<
        string,
        unknown
      >;
      const kind = String(data.type ?? "");

      if (kind === "phase_changed") {
        const nextPhase = String(data.phase ?? "icebreaker") as InterviewPhase;
        setPhase(nextPhase);
        if (typeof data.difficulty === "string") setDifficulty(data.difficulty);
        pushEvent(kind, `Phase → ${nextPhase.replaceAll("_", " ")}`, "accent");
      } else if (kind === "difficulty_changed") {
        const diff = String(data.difficulty ?? "intermediate");
        setDifficulty(diff);
        pushEvent(kind, `Difficulty → ${diff}`, "warn");
      } else if (kind === "transcript_turn") {
        const role = data.role === "candidate" ? "candidate" : "interviewer";
        const text = String(data.text ?? "").trim();
        const turnPhase = String(data.phase ?? phase) as InterviewPhase;
        if (!text) return;
        setTranscript((prev) => {
          const last = prev[prev.length - 1];
          if (last && last.role === role && last.text === text) return prev;
          return [
            ...prev,
            {
              id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
              role,
              text,
              phase: turnPhase,
              ts: String(data.ts ?? new Date().toISOString()),
            },
          ];
        });
      } else if (kind === "eou") {
        const sid = String(data.speech_id ?? "unknown");
        upsertTurn(sid, (cur) => ({
          ...cur,
          eouDelayMs: Number(data.eou_delay_ms ?? cur.eouDelayMs),
          transcriptionDelayMs: Number(
            data.transcription_delay_ms ?? cur.transcriptionDelayMs,
          ),
          hookDelayMs: Number(
            data.on_user_turn_completed_delay_ms ?? cur.hookDelayMs,
          ),
        }));
      } else if (kind === "llm") {
        const sid = String(data.speech_id ?? "unknown");
        const cancelled = Boolean(data.cancelled);
        setLlmCalls((n) => n + 1);
        if (cancelled) setLlmCancelled((n) => n + 1);
        upsertTurn(sid, (cur) => ({
          ...cur,
          llmTtftMs: Number(data.ttft_ms ?? cur.llmTtftMs),
          llmDurationMs: Number(data.duration_ms ?? cur.llmDurationMs),
          promptTokens:
            data.prompt_tokens !== undefined ? Number(data.prompt_tokens) : cur.promptTokens,
          completionTokens:
            data.completion_tokens !== undefined
              ? Number(data.completion_tokens)
              : cur.completionTokens,
          llmLabel: data.label ? String(data.label) : cur.llmLabel,
          llmCancelled: cancelled,
        }));
      } else if (kind === "tts") {
        const sid = String(data.speech_id ?? "unknown");
        const cancelled = Boolean(data.tts_cancelled);
        upsertTurn(sid, (cur) => ({
          ...cur,
          eouDelayMs:
            data.eou_delay_ms !== null && data.eou_delay_ms !== undefined
              ? Number(data.eou_delay_ms)
              : cur.eouDelayMs,
          llmTtftMs:
            data.llm_ttft_ms !== null && data.llm_ttft_ms !== undefined
              ? Number(data.llm_ttft_ms)
              : cur.llmTtftMs,
          ttsTtfbMs:
            data.tts_ttfb_ms !== null && data.tts_ttfb_ms !== undefined
              ? Number(data.tts_ttfb_ms)
              : cur.ttsTtfbMs,
          ttsDurationS:
            data.tts_duration_s !== null && data.tts_duration_s !== undefined
              ? Number(data.tts_duration_s)
              : cur.ttsDurationS,
          ttsCancelled: cancelled,
          approxE2eMs:
            data.approx_e2e_ms !== null && data.approx_e2e_ms !== undefined
              ? Number(data.approx_e2e_ms)
              : cur.approxE2eMs,
        }));
      } else if (kind === "interruption") {
        const count = Number(data.num_interruptions ?? 1);
        setInterruptions((n) => n + count);
        pushEvent(kind, "Adaptive interruption detected", "danger");
      } else if (kind === "llm_availability_changed") {
        setFallbacks((n) => n + 1);
        pushEvent(kind, "LLM fallback triggered", "warn");
      } else if (kind === "resume_parsed") {
        const info = data as unknown as ParsedResumeInfo;
        setResumeInfo(info);
        const projCount = info.project_names?.length ?? 0;
        const ktCount = info.keyterms_added?.length ?? 0;
        pushEvent(
          kind,
          `Resume loaded (${projCount} projects, ${ktCount} STT keyterms)`,
          "accent",
        );
      } else if (kind === "grading_started") {
        setIsGrading(true);
        pushEvent(kind, "Grading transcript with Gemini…", "accent");
      } else if (kind === "session_summary") {
        summaryRef.current = (data.summary ?? null) as LatencySummary | null;
      } else if (kind === "scorecard_ready") {
        if (endTimerRef.current) clearTimeout(endTimerRef.current);
        onFinish({
          scorecard: (data.scorecard ?? null) as InterviewScorecard | null,
          transcript: transcriptRef.current,
          latencySummary: summaryRef.current,
        });
      }
    } catch {
      // Ignore malformed telemetry packets safely.
    }
  });

  const handleToggleMic = async () => {
    const enabled = localParticipant.isMicrophoneEnabled;
    await localParticipant.setMicrophoneEnabled(!enabled);
  };

  const handleFinishAndGrade = async () => {
    if (isGrading) return;
    setIsGrading(true);
    pushEvent("control", "Requested scorecard grading…", "accent");
    try {
      const payload = new TextEncoder().encode(
        JSON.stringify({ type: "end_interview" }),
      );
      await localParticipant.publishData(payload, {
        reliable: true,
        topic: "voxora.control",
      });
    } catch {
      onFinish({
        scorecard: null,
        transcript: transcriptRef.current,
        latencySummary: summaryRef.current,
      });
      return;
    }

    // Fallback timeout if agent fails to publish scorecard_ready
    endTimerRef.current = setTimeout(() => {
      onFinish({
        scorecard: null,
        transcript: transcriptRef.current,
        latencySummary: summaryRef.current,
      });
    }, 25000);
  };

  const latestE2e = [...turns]
    .reverse()
    .find((t) => t.approxE2eMs !== null)?.approxE2eMs;

  const statusLabel = isGrading
    ? "Grading interview…"
    : agentState === "speaking"
      ? "Voxora speaking"
      : agentState === "thinking"
        ? "Thinking…"
        : agentState === "listening"
          ? "Listening (pause freely)"
          : "Connecting to agent…";

  const activePhaseIdx = Math.max(
    0,
    PHASE_STEPS.findIndex((p) => p.id === phase),
  );
  const micEnabled = localParticipant.isMicrophoneEnabled;

  return (
    <div className="flex h-full w-full flex-col lg:flex-row">
      {/* Main Studio Stage */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Header */}
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[#202837] bg-[#090b0f]/90 px-5 py-3">
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-100">
              <img
                src="/logo.png"
                alt="Voxora"
                width={22}
                height={22}
                className="h-[22px] w-[22px] object-contain"
              />
              Voxora
            </div>
            <span className="h-4 w-px bg-[#202837]" />
            <span className="text-xs text-slate-300">{trackLabel}</span>
            <span className="rounded-md border border-[#202837] bg-[#11151c] px-2 py-0.5 text-[11px] font-mono-tabular uppercase text-slate-400">
              {difficulty}
            </span>
          </div>

          {/* Phase Stepper */}
          <div className="flex items-center gap-1">
            {PHASE_STEPS.map((step, i) => {
              const isCurrent = step.id === phase;
              const isDone = phase === "completed" || i < activePhaseIdx;
              return (
                <div key={step.id} className="flex items-center gap-1">
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                      isCurrent
                        ? "border-teal-400/50 bg-teal-400/15 text-teal-200"
                        : isDone
                          ? "border-[#202837] bg-[#11151c] text-teal-400/80"
                          : "border-transparent text-slate-500"
                    }`}
                  >
                    {step.label}
                  </span>
                  {i < PHASE_STEPS.length - 1 && (
                    <span className="text-[10px] text-slate-600">›</span>
                  )}
                </div>
              );
            })}
          </div>
        </header>

        {/* Visualizer Hero */}
        <div className="flex flex-col items-center justify-center border-b border-[#202837] bg-[radial-gradient(ellipse_at_center,_rgba(45,212,191,0.08)_0%,_rgba(9,11,15,0)_65%)] px-6 py-8">
          <div className="flex h-24 w-full max-w-sm items-center justify-center">
            {audioTrack ? (
              <BarVisualizer
                state={agentState}
                barCount={7}
                trackRef={audioTrack}
                className="h-20 w-full"
              />
            ) : (
              <div className="flex items-center gap-2 text-slate-500">
                <Loader2 className="h-5 w-5 animate-spin text-teal-400" />
                <span className="text-sm">Waiting for Voxora worker to join…</span>
              </div>
            )}
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
            <div className="flex items-center gap-2 rounded-full border border-[#202837] bg-[#11151c] px-3.5 py-1 text-xs font-medium text-slate-200">
              <span
                className={`h-2 w-2 rounded-full ${
                  isGrading
                    ? "animate-pulse bg-amber-400"
                    : agentState === "speaking"
                      ? "bg-teal-400 shadow-[0_0_8px_rgba(45,212,191,0.8)]"
                      : agentState === "thinking"
                        ? "animate-pulse bg-sky-400"
                        : "bg-emerald-400"
                }`}
              />
              {statusLabel}
            </div>
            {resumeInfo && (resumeInfo.project_names?.length ?? 0) > 0 && (
              <span className="rounded-full border border-teal-400/30 bg-teal-400/10 px-3 py-1 text-[11px] font-mono-tabular text-teal-200">
                Resume: {resumeInfo.project_names?.slice(0, 2).join(", ")}
                {(resumeInfo.keyterms_added?.length ?? 0) > 0
                  ? ` · +${resumeInfo.keyterms_added?.length} STT terms`
                  : ""}
              </span>
            )}
          </div>
        </div>

        {/* Live Transcript Feed */}
        <div ref={scrollRef} className="flex-1 overflow-y-auto px-6 py-5">
          <div className="mx-auto max-w-2xl space-y-3">
            {transcript.length === 0 ? (
              <p className="py-8 text-center text-sm text-slate-500">
                Your live conversation transcript will appear here as soon as Voxora greets you.
              </p>
            ) : (
              transcript.map((entry) => (
                <div
                  key={entry.id}
                  className={`flex flex-col ${
                    entry.role === "candidate" ? "items-end" : "items-start"
                  }`}
                >
                  <div className="mb-1 flex items-center gap-2 text-[10px] font-mono-tabular uppercase tracking-wider text-slate-500">
                    <span>{entry.role === "candidate" ? "You" : "Voxora"}</span>
                    <span>· {entry.phase.replaceAll("_", " ")}</span>
                  </div>
                  <div
                    className={`max-w-[85%] rounded-2xl border px-4 py-2.5 text-sm leading-relaxed ${
                      entry.role === "candidate"
                        ? "border-teal-400/30 bg-teal-400/10 text-teal-50"
                        : "border-[#202837] bg-[#11151c] text-slate-200"
                    }`}
                  >
                    {entry.text}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Bottom Control Bar */}
        <footer className="border-t border-[#202837] bg-[#090b0f]/95 px-5 py-3.5">
          <div className="mx-auto flex max-w-2xl items-center justify-between gap-3">
            <button
              type="button"
              onClick={handleToggleMic}
              className={`inline-flex items-center gap-2 rounded-xl border px-4 py-2.5 text-xs font-semibold transition ${
                micEnabled
                  ? "border-[#202837] bg-[#11151c] text-slate-100 hover:border-slate-600"
                  : "border-rose-500/40 bg-rose-500/15 text-rose-200 hover:bg-rose-500/20"
              }`}
            >
              {micEnabled ? <Mic className="h-4 w-4 text-teal-300" /> : <MicOff className="h-4 w-4" />}
              {micEnabled ? "Mic On" : "Muted"}
            </button>

            <button
              type="button"
              onClick={() => setDrawerOpen((v) => !v)}
              className={`inline-flex items-center gap-2 rounded-xl border px-3.5 py-2.5 text-xs font-medium transition ${
                drawerOpen
                  ? "border-teal-400/40 bg-teal-400/10 text-teal-200"
                  : "border-[#202837] bg-[#11151c] text-slate-300 hover:border-slate-600"
              }`}
            >
              <Activity className="h-3.5 w-3.5" />
              Telemetry
              {latestE2e !== undefined && latestE2e !== null && (
                <span className="rounded bg-[#090b0f] px-1.5 py-0.5 font-mono-tabular text-[10px] text-teal-300">
                  {Math.round(latestE2e)}ms
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={handleFinishAndGrade}
              disabled={isGrading}
              className="inline-flex items-center gap-2 rounded-xl border border-rose-500/40 bg-rose-500/15 px-4 py-2.5 text-xs font-semibold text-rose-200 transition hover:bg-rose-500/25 disabled:cursor-wait disabled:opacity-70"
            >
              {isGrading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <PhoneOff className="h-3.5 w-3.5" />
              )}
              {isGrading ? "Grading…" : "Finish & Grade"}
            </button>
          </div>
        </footer>
      </div>

      {/* Collapsible Telemetry Drawer */}
      <TelemetryDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        turns={turns}
        events={events}
        llmCalls={llmCalls}
        llmCancelled={llmCancelled}
        interruptions={interruptions}
        fallbacks={fallbacks}
      />
    </div>
  );
}
