"use client";

import { useState } from "react";
import {
  Activity,
  ArrowRight,
  BrainCircuit,
  ChevronDown,
  ChevronUp,
  Cpu,
  Eye,
  Mic,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { Difficulty, TRACK_PRESETS, TrackPreset } from "@/lib/types";

interface LobbyProps {
  onStart: (opts: {
    track: TrackPreset;
    difficulty: Difficulty;
    resumeSummary: string;
  }) => Promise<void>;
  isStarting: boolean;
  error: string | null;
}

const TRACK_ICONS: Record<string, typeof Sparkles> = {
  "applied-llm": Sparkles,
  "ml-systems": Cpu,
  "core-ml": BrainCircuit,
  "cv-multimodal": Eye,
};

const DIFFICULTIES: { id: Difficulty; label: string }[] = [
  { id: "foundational", label: "Foundational" },
  { id: "intermediate", label: "Intermediate" },
  { id: "advanced", label: "Advanced" },
];

export function Lobby({ onStart, isStarting, error }: LobbyProps) {
  const [selectedId, setSelectedId] = useState<string>(TRACK_PRESETS[0].id);
  const [difficulty, setDifficulty] = useState<Difficulty>("intermediate");
  const [showContext, setShowContext] = useState(false);
  const [resumeSummary, setResumeSummary] = useState("");

  const activeTrack =
    TRACK_PRESETS.find((t) => t.id === selectedId) ?? TRACK_PRESETS[0];

  const handleLaunch = async () => {
    await onStart({
      track: activeTrack,
      difficulty,
      resumeSummary: resumeSummary.trim(),
    });
  };

  return (
    <div className="min-h-screen flex flex-col">
      {/* Top Bar */}
      <header className="border-b border-[#202837] bg-[#090b0f]/80 backdrop-blur-md">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-teal-400/30 bg-teal-400/10 text-teal-300">
              <Mic className="h-4 w-4" />
            </div>
            <span className="text-base font-semibold tracking-tight text-slate-100">
              Voxora
            </span>
            <span className="rounded-full border border-[#202837] bg-[#11151c] px-2 py-0.5 text-[11px] font-medium text-slate-400">
              Voice AI Lab
            </span>
          </div>
          <div className="flex items-center gap-2 text-xs text-slate-400 font-mono-tabular">
            <span className="inline-block h-2 w-2 rounded-full bg-teal-400 shadow-[0_0_8px_rgba(45,212,191,0.7)]" />
            LiveKit · Deepgram · Groq
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col justify-center px-6 py-12">
        <div className="mb-10 max-w-2xl">
          <p className="mb-3 text-xs font-medium uppercase tracking-[0.18em] text-teal-300">
            Real-Time Voice Systems · No Sign-In Required
          </p>
          <h1 className="text-4xl font-semibold tracking-tight text-slate-50 sm:text-5xl">
            Practice AI/ML interviews with{" "}
            <span className="text-teal-300">live latency visibility.</span>
          </h1>
          <p className="mt-4 text-base leading-relaxed text-slate-400">
            Semantic turn detection lets you pause and think without getting cut off.
            Interrupt mid-question anytime, inspect per-turn EOU/TTFT/TTFB timings, and
            finish with a quote-verified rubric scorecard.
          </p>
        </div>

        {/* Track Selection Grid */}
        <section className="mb-6">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-xs font-medium uppercase tracking-wider text-slate-400">
              1. Pick an interview track
            </h2>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {TRACK_PRESETS.map((track) => {
              const Icon = TRACK_ICONS[track.id] ?? Sparkles;
              const selected = track.id === selectedId;
              return (
                <button
                  key={track.id}
                  type="button"
                  onClick={() => setSelectedId(track.id)}
                  className={`group rounded-xl border p-4 text-left transition-all ${
                    selected
                      ? "border-teal-400/60 bg-teal-400/[0.06] shadow-[0_0_24px_rgba(45,212,191,0.08)]"
                      : "border-[#202837] bg-[#11151c] hover:border-slate-600 hover:bg-[#161b24]"
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      <div
                        className={`flex h-8 w-8 items-center justify-center rounded-lg border ${
                          selected
                            ? "border-teal-400/40 bg-teal-400/15 text-teal-300"
                            : "border-[#202837] bg-[#090b0f] text-slate-400 group-hover:text-slate-200"
                        }`}
                      >
                        <Icon className="h-4 w-4" />
                      </div>
                      <span className="font-medium text-slate-100">
                        {track.label}
                      </span>
                    </div>
                    <span
                      className={`mt-1 h-2.5 w-2.5 rounded-full border ${
                        selected
                          ? "border-teal-300 bg-teal-400"
                          : "border-slate-600 bg-transparent"
                      }`}
                    />
                  </div>
                  <p className="mt-2.5 text-sm text-slate-400">{track.tagline}</p>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {track.topics.map((topic) => (
                      <span
                        key={topic}
                        className="rounded-md border border-[#202837] bg-[#090b0f]/70 px-2 py-0.5 text-[11px] font-mono-tabular text-slate-400"
                      >
                        {topic}
                      </span>
                    ))}
                  </div>
                </button>
              );
            })}
          </div>
        </section>

        {/* Difficulty + Optional Context */}
        <section className="mb-8 grid gap-4 rounded-xl border border-[#202837] bg-[#11151c] p-4 sm:grid-cols-[auto_1fr] sm:items-center">
          <div>
            <p className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-400">
              2. Starting depth
            </p>
            <div className="inline-flex rounded-lg border border-[#202837] bg-[#090b0f] p-1">
              {DIFFICULTIES.map((d) => (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => setDifficulty(d.id)}
                  className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    difficulty === d.id
                      ? "bg-teal-400/15 text-teal-200 border border-teal-400/30"
                      : "text-slate-400 hover:text-slate-200 border border-transparent"
                  }`}
                >
                  {d.label}
                </button>
              ))}
            </div>
          </div>

          <div className="sm:border-l sm:border-[#202837] sm:pl-4">
            <button
              type="button"
              onClick={() => setShowContext((v) => !v)}
              className="flex w-full items-center justify-between text-xs font-medium text-slate-300 hover:text-teal-300"
            >
              <span>Optional: Add a short project or resume blurb</span>
              {showContext ? (
                <ChevronUp className="h-4 w-4 text-slate-400" />
              ) : (
                <ChevronDown className="h-4 w-4 text-slate-400" />
              )}
            </button>
            {showContext && (
              <textarea
                value={resumeSummary}
                onChange={(e) => setResumeSummary(e.target.value)}
                maxLength={600}
                rows={3}
                placeholder="e.g., Built a hybrid BM25 + FAISS RAG pipeline over 25k technical PDFs, reranked with bge-reranker-base, evaluated recall@10 and p95 latency."
                className="mt-2.5 w-full resize-none rounded-lg border border-[#202837] bg-[#090b0f] px-3 py-2 text-sm text-slate-200 placeholder:text-slate-500 focus:border-teal-400/50 focus:outline-none"
              />
            )}
          </div>
        </section>

        {error && (
          <div className="mb-5 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
            {error}
          </div>
        )}

        {/* CTA + Capabilities */}
        <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
          <button
            type="button"
            onClick={handleLaunch}
            disabled={isStarting}
            className="inline-flex items-center gap-2.5 rounded-xl bg-teal-400 px-6 py-3 text-sm font-semibold text-[#041413] shadow-[0_0_24px_rgba(45,212,191,0.28)] transition hover:bg-teal-300 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Mic className="h-4 w-4" />
            {isStarting ? "Connecting to LiveKit..." : "Start Voice Interview"}
            <ArrowRight className="h-4 w-4" />
          </button>

          <div className="flex flex-wrap items-center gap-4 text-xs text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <Activity className="h-3.5 w-3.5 text-teal-400" />
              Semantic turn-taking
            </span>
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck className="h-3.5 w-3.5 text-teal-400" />
              Quote-verified grading
            </span>
          </div>
        </div>
      </main>
    </div>
  );
}
