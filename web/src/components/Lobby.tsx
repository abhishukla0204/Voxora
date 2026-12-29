"use client";

import { useRef, useState } from "react";
import {
  Activity,
  ArrowRight,
  BrainCircuit,
  ChevronDown,
  ChevronUp,
  Cpu,
  Eye,
  FileText,
  Loader2,
  Mic,
  ShieldCheck,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import { Difficulty, TRACK_PRESETS, TrackPreset } from "@/lib/types";

interface LobbyProps {
  onStart: (opts: {
    track: TrackPreset;
    difficulty: Difficulty;
    resumeText: string;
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
  const [resumeText, setResumeText] = useState("");
  const [resumeMeta, setResumeMeta] = useState<{
    filename: string;
    totalPages: number;
    charCount: number;
    truncated: boolean;
  } | null>(null);
  const [isParsingPdf, setIsParsingPdf] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const activeTrack =
    TRACK_PRESETS.find((t) => t.id === selectedId) ?? TRACK_PRESETS[0];

  const handlePdfUpload = async (file: File) => {
    setPdfError(null);
    setIsParsingPdf(true);
    setShowContext(true);
    try {
      const formData = new FormData();
      formData.append("file", file);
      const res = await fetch("/api/resume", { method: "POST", body: formData });
      const data = (await res.json()) as {
        filename?: string;
        totalPages?: number;
        charCount?: number;
        truncated?: boolean;
        text?: string;
        error?: string;
      };
      if (!res.ok || !data.text) {
        setResumeMeta(null);
        setPdfError(
          data.error ||
            "Could not extract text from that PDF. Please paste your resume text below.",
        );
        return;
      }
      setResumeText(data.text);
      setResumeMeta({
        filename: data.filename || file.name,
        totalPages: data.totalPages || 1,
        charCount: data.charCount || data.text.length,
        truncated: Boolean(data.truncated),
      });
    } catch {
      setPdfError(
        "Could not read that PDF. Please upload a text-based PDF or paste your resume text below.",
      );
    } finally {
      setIsParsingPdf(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleClearResume = () => {
    setResumeText("");
    setResumeMeta(null);
    setPdfError(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const handleLaunch = async () => {
    await onStart({
      track: activeTrack,
      difficulty,
      resumeText: resumeText.trim(),
    });
  };

  return (
    <div className="min-h-screen flex flex-col">
      {/* Top Bar */}
      <header className="border-b border-[#202837] bg-[#090b0f]/80 backdrop-blur-md">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-2.5">
            <img
              src="/logo.png"
              alt="Voxora"
              width={32}
              height={32}
              className="h-8 w-8 object-contain"
            />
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
              <span className="inline-flex items-center gap-2">
                <FileText className="h-3.5 w-3.5 text-teal-400" />
                Optional: Tailor to your resume (text PDF or paste)
                {resumeText.trim().length > 0 && !showContext && (
                  <span className="rounded-full border border-teal-400/30 bg-teal-400/10 px-2 py-0.5 text-[10px] font-mono-tabular text-teal-200">
                    attached
                  </span>
                )}
              </span>
              {showContext ? (
                <ChevronUp className="h-4 w-4 text-slate-400" />
              ) : (
                <ChevronDown className="h-4 w-4 text-slate-400" />
              )}
            </button>
            {showContext && (
              <div className="mt-3 space-y-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept="application/pdf,.pdf"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) void handlePdfUpload(f);
                    }}
                  />
                  <button
                    type="button"
                    disabled={isParsingPdf}
                    onClick={() => fileInputRef.current?.click()}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#202837] bg-[#090b0f] px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-teal-400/50 hover:text-teal-200 disabled:opacity-60"
                  >
                    {isParsingPdf ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-teal-400" />
                    ) : (
                      <Upload className="h-3.5 w-3.5 text-teal-400" />
                    )}
                    {isParsingPdf ? "Reading PDF…" : "Upload text PDF"}
                  </button>

                  {resumeMeta && (
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-400/30 bg-teal-400/10 px-2.5 py-1 text-[11px] font-mono-tabular text-teal-200">
                      {resumeMeta.filename} · {resumeMeta.totalPages}p ·{" "}
                      {(resumeMeta.charCount / 1000).toFixed(1)} KB
                      {resumeMeta.truncated ? " (trimmed)" : ""}
                      <button
                        type="button"
                        onClick={handleClearResume}
                        className="ml-0.5 text-teal-300/80 hover:text-white"
                        aria-label="Remove resume"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </span>
                  )}

                  {!resumeMeta && resumeText.trim().length > 0 && (
                    <button
                      type="button"
                      onClick={handleClearResume}
                      className="text-[11px] text-slate-400 hover:text-rose-300"
                    >
                      Clear text
                    </button>
                  )}
                </div>

                {pdfError && (
                  <p className="rounded-lg border border-amber-400/30 bg-amber-400/10 px-3 py-2 text-xs text-amber-200">
                    {pdfError}
                  </p>
                )}

                <textarea
                  value={resumeText}
                  onChange={(e) => {
                    setResumeText(e.target.value);
                    if (resumeMeta) setResumeMeta(null);
                  }}
                  maxLength={8000}
                  rows={4}
                  placeholder="Paste your resume text (or a project summary) here — or upload a text-based PDF above (image/scanned PDFs aren't supported)."
                  className="w-full resize-y rounded-lg border border-[#202837] bg-[#090b0f] px-3 py-2 text-xs leading-relaxed text-slate-200 placeholder:text-slate-500 focus:border-teal-400/50 focus:outline-none"
                />
                <div className="flex items-center justify-between text-[11px] text-slate-500">
                  <span>Processed in memory for this session — never stored.</span>
                  <span className="font-mono-tabular">
                    {resumeText.length}/8000
                  </span>
                </div>
              </div>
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
