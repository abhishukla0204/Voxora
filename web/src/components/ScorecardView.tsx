"use client";

import {
  CheckCircle2,
  Download,
  RotateCcw,
  ShieldCheck,
  Target,
  AlertTriangle,
} from "lucide-react";
import {
  InterviewScorecard,
  LatencySummary,
  TranscriptEntry,
  formatCriterionTitle,
  scorecardToMarkdown,
} from "@/lib/types";

interface ScorecardViewProps {
  scorecard: InterviewScorecard | null;
  transcript: TranscriptEntry[];
  latencySummary: LatencySummary | null;
  onRestart: () => void;
}

function triggerDownload(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function signalBadgeClass(signal: string): string {
  if (signal === "strong_hire" || signal === "hire") {
    return "border-teal-400/40 bg-teal-400/15 text-teal-200";
  }
  if (signal === "lean_hire") {
    return "border-amber-400/40 bg-amber-400/15 text-amber-200";
  }
  return "border-rose-400/40 bg-rose-400/15 text-rose-200";
}

export function ScorecardView({
  scorecard,
  transcript,
  latencySummary,
  onRestart,
}: ScorecardViewProps) {
  if (!scorecard) {
    return (
      <div className="mx-auto flex min-h-screen max-w-3xl flex-col justify-center px-6 py-12">
        <div className="rounded-2xl border border-[#202837] bg-[#11151c] p-8">
          <h1 className="text-2xl font-semibold text-slate-100">Session ended</h1>
          <p className="mt-2 text-sm text-slate-400">
            No rubric scorecard was received before disconnecting. You can review the
            captured transcript below or start a new session and click{" "}
            <span className="font-medium text-teal-300">Finish &amp; Grade</span>.
          </p>
          {transcript.length > 0 && (
            <div className="mt-6 max-h-64 space-y-2 overflow-y-auto rounded-lg border border-[#202837] bg-[#090b0f] p-4 text-sm">
              {transcript.map((t) => (
                <div key={t.id}>
                  <span className="mr-2 text-xs font-mono-tabular uppercase text-teal-300">
                    {t.role === "candidate" ? "You" : "Voxora"}:
                  </span>
                  <span className="text-slate-300">{t.text}</span>
                </div>
              ))}
            </div>
          )}
          <button
            type="button"
            onClick={onRestart}
            className="mt-6 inline-flex items-center gap-2 rounded-xl bg-teal-400 px-5 py-2.5 text-sm font-semibold text-[#041413] hover:bg-teal-300"
          >
            <RotateCcw className="h-4 w-4" />
            Start Another Interview
          </button>
        </div>
      </div>
    );
  }

  const qv = scorecard.quote_verification;
  const lat = scorecard.metadata.latency_summary ?? latencySummary ?? {};

  return (
    <div className="min-h-screen bg-[#090b0f] px-6 py-10">
      <div className="mx-auto max-w-5xl space-y-6">
        {/* Header Card */}
        <header className="rounded-2xl border border-[#202837] bg-[#11151c] p-6 sm:p-8">
          <div className="flex flex-col justify-between gap-6 sm:flex-row sm:items-start">
            <div className="max-w-2xl">
              <div className="mb-3 flex flex-wrap items-center gap-2">
                <span
                  className={`rounded-full border px-3 py-0.5 text-xs font-semibold uppercase tracking-wide ${signalBadgeClass(
                    scorecard.hire_signal,
                  )}`}
                >
                  {scorecard.hire_signal.replaceAll("_", " ")}
                </span>
                <span className="inline-flex items-center gap-1 rounded-full border border-teal-400/30 bg-teal-400/10 px-2.5 py-0.5 text-xs font-mono-tabular text-teal-200">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {qv.verified_quotes}/{qv.total_quotes} quotes verified (
                  {Math.round(qv.verified_ratio * 100)}%)
                </span>
                <span className="rounded-full border border-[#202837] bg-[#090b0f] px-2.5 py-0.5 text-xs font-mono-tabular text-slate-400">
                  {scorecard.metadata.grader_provider}/{scorecard.metadata.grader_model}
                </span>
              </div>
              <h1 className="text-3xl font-semibold tracking-tight text-slate-50">
                Interview Scorecard
              </h1>
              <p className="mt-3 text-sm leading-relaxed text-slate-300">
                {scorecard.summary}
              </p>
            </div>

            <div className="flex shrink-0 flex-col items-start rounded-xl border border-[#202837] bg-[#090b0f] px-5 py-4 sm:items-end">
              <span className="text-[11px] uppercase tracking-wider text-slate-500">
                Overall Score
              </span>
              <span className="mt-1 font-mono-tabular text-4xl font-semibold text-teal-300">
                {scorecard.overall_score.toFixed(1)}
                <span className="text-lg text-slate-500"> / 5.0</span>
              </span>
            </div>
          </div>

          <div className="mt-6 flex flex-wrap items-center gap-3 border-t border-[#202837] pt-5">
            <button
              type="button"
              onClick={onRestart}
              className="inline-flex items-center gap-2 rounded-lg bg-teal-400 px-4 py-2 text-xs font-semibold text-[#041413] hover:bg-teal-300"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              New Interview
            </button>
            <button
              type="button"
              onClick={() =>
                triggerDownload(
                  "voxora-scorecard.md",
                  scorecardToMarkdown(scorecard),
                  "text/markdown",
                )
              }
              className="inline-flex items-center gap-2 rounded-lg border border-[#202837] bg-[#090b0f] px-4 py-2 text-xs font-medium text-slate-200 hover:border-slate-600"
            >
              <Download className="h-3.5 w-3.5" />
              Download Markdown
            </button>
            <button
              type="button"
              onClick={() =>
                triggerDownload(
                  "voxora-scorecard.json",
                  JSON.stringify(scorecard, null, 2),
                  "application/json",
                )
              }
              className="inline-flex items-center gap-2 rounded-lg border border-[#202837] bg-[#090b0f] px-4 py-2 text-xs font-medium text-slate-200 hover:border-slate-600"
            >
              <Download className="h-3.5 w-3.5" />
              Download JSON
            </button>
          </div>
        </header>

        {/* Rubric Breakdown */}
        <section className="grid gap-4 md:grid-cols-2">
          {scorecard.criteria.map((c) => (
            <div
              key={c.name}
              className="rounded-xl border border-[#202837] bg-[#11151c] p-5"
            >
              <div className="flex items-center justify-between gap-3">
                <h2 className="text-sm font-semibold text-slate-100">
                  {formatCriterionTitle(c.name)}
                </h2>
                <span className="font-mono-tabular text-sm font-semibold text-teal-300">
                  {c.score}/5
                </span>
              </div>
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[#090b0f]">
                <div
                  className="h-full rounded-full bg-teal-400"
                  style={{ width: `${(c.score / 5) * 100}%` }}
                />
              </div>
              <p className="mt-3 text-sm leading-relaxed text-slate-300">
                {c.rationale}
              </p>
              {c.evidence_quotes.length > 0 && (
                <div className="mt-3 space-y-1.5">
                  {c.evidence_quotes.map((q, i) => (
                    <blockquote
                      key={i}
                      className="rounded-md border border-[#202837] bg-[#090b0f] px-3 py-1.5 text-xs italic text-slate-400"
                    >
                      &ldquo;{q}&rdquo;
                    </blockquote>
                  ))}
                </div>
              )}
              <p className="mt-3 text-xs text-teal-200/90">
                <span className="font-semibold">Next step:</span> {c.improvement_tip}
              </p>
            </div>
          ))}
        </section>

        {/* Strengths, Gaps & Drill */}
        <section className="grid gap-4 md:grid-cols-3">
          <div className="rounded-xl border border-[#202837] bg-[#11151c] p-5">
            <h3 className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-teal-300">
              <CheckCircle2 className="h-4 w-4" />
              Top Strengths
            </h3>
            <ul className="space-y-2 text-sm text-slate-300">
              {scorecard.top_strengths.map((s, i) => (
                <li key={i}>• {s}</li>
              ))}
            </ul>
          </div>
          <div className="rounded-xl border border-[#202837] bg-[#11151c] p-5">
            <h3 className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-amber-300">
              <AlertTriangle className="h-4 w-4" />
              Priority Gaps
            </h3>
            <ul className="space-y-2 text-sm text-slate-300">
              {scorecard.priority_gaps.map((g, i) => (
                <li key={i}>• {g}</li>
              ))}
            </ul>
          </div>
          <div className="rounded-xl border border-[#202837] bg-[#11151c] p-5">
            <h3 className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-sky-300">
              <Target className="h-4 w-4" />
              Suggested Next Drill
            </h3>
            <p className="text-sm leading-relaxed text-slate-300">
              {scorecard.suggested_next_drill}
            </p>
          </div>
        </section>

        {/* Latency Summary Footer */}
        {(lat.llm_calls ?? 0) > 0 && (
          <section className="rounded-xl border border-[#202837] bg-[#11151c] p-5">
            <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
              Session Voice Pipeline Telemetry
            </h3>
            <div className="grid grid-cols-2 gap-3 font-mono-tabular text-xs sm:grid-cols-5">
              <div>
                <div className="text-slate-500">EOU p50/p95</div>
                <div className="mt-1 text-slate-200">
                  {lat.eou_ms?.p50 ?? "—"} / {lat.eou_ms?.p95 ?? "—"} ms
                </div>
              </div>
              <div>
                <div className="text-slate-500">LLM TTFT p50</div>
                <div className="mt-1 text-slate-200">
                  {lat.llm_ttft_ms?.p50 ?? "—"} ms
                </div>
              </div>
              <div>
                <div className="text-slate-500">TTS TTFB p50</div>
                <div className="mt-1 text-slate-200">
                  {lat.tts_ttfb_ms?.p50 ?? "—"} ms
                </div>
              </div>
              <div>
                <div className="text-slate-500">Approx E2E p50</div>
                <div className="mt-1 text-teal-300">
                  {lat.approx_e2e_ms?.p50 ?? "—"} ms
                </div>
              </div>
              <div>
                <div className="text-slate-500">LLM Calls (Canc)</div>
                <div className="mt-1 text-slate-200">
                  {lat.llm_calls} ({lat.llm_cancelled_calls ?? 0})
                </div>
              </div>
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
