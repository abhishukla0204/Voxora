"use client";

import { Activity, X } from "lucide-react";
import { TelemetryEventLog, TurnLatency, percentile } from "@/lib/types";

interface TelemetryDrawerProps {
  open: boolean;
  onClose: () => void;
  turns: TurnLatency[];
  events: TelemetryEventLog[];
  llmCalls: number;
  llmCancelled: number;
  interruptions: number;
  fallbacks: number;
}

function fmtMs(val: number | null): string {
  return val === null ? "—" : `${Math.round(val)}ms`;
}

export function TelemetryDrawer({
  open,
  onClose,
  turns,
  events,
  llmCalls,
  llmCancelled,
  interruptions,
  fallbacks,
}: TelemetryDrawerProps) {
  if (!open) return null;

  const eouVals = turns
    .map((t) => t.eouDelayMs)
    .filter((v): v is number => v !== null);
  const ttftVals = turns
    .filter((t) => !t.llmCancelled)
    .map((t) => t.llmTtftMs)
    .filter((v): v is number => v !== null);
  const ttfbVals = turns
    .filter((t) => !t.ttsCancelled)
    .map((t) => t.ttsTtfbMs)
    .filter((v): v is number => v !== null);
  const e2eVals = turns
    .filter((t) => !t.ttsCancelled)
    .map((t) => t.approxE2eMs)
    .filter((v): v is number => v !== null);

  const latest = [...turns]
    .reverse()
    .find((t) => t.eouDelayMs !== null && t.llmTtftMs !== null && t.ttsTtfbMs !== null);
  const latestTotal =
    latest && latest.eouDelayMs !== null && latest.llmTtftMs !== null && latest.ttsTtfbMs !== null
      ? Math.max(1, latest.eouDelayMs + latest.llmTtftMs + latest.ttsTtfbMs)
      : 0;

  return (
    <aside className="flex h-full w-full flex-col border-l border-[#202837] bg-[#0d1016] lg:w-[360px] shrink-0">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-[#202837] px-4 py-3">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-200">
          <Activity className="h-3.5 w-3.5 text-teal-400" />
          Live Latency Waterfall
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md p-1 text-slate-400 hover:bg-[#161b24] hover:text-slate-200"
          aria-label="Close telemetry drawer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {/* Latest Turn Waterfall Bar */}
        <section className="rounded-xl border border-[#202837] bg-[#11151c] p-3.5">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
              Latest turn breakdown
            </span>
            <span className="font-mono-tabular text-xs font-semibold text-teal-300">
              {latest?.approxE2eMs ? `${Math.round(latest.approxE2eMs)}ms E2E` : "Waiting..."}
            </span>
          </div>

          {latest && latestTotal > 0 ? (
            <>
              <div className="flex h-3 w-full overflow-hidden rounded-full bg-[#090b0f]">
                <div
                  className="bg-amber-400/90 transition-all"
                  style={{ width: `${((latest.eouDelayMs ?? 0) / latestTotal) * 100}%` }}
                  title={`EOU: ${latest.eouDelayMs}ms`}
                />
                <div
                  className="bg-teal-400 transition-all"
                  style={{ width: `${((latest.llmTtftMs ?? 0) / latestTotal) * 100}%` }}
                  title={`LLM TTFT: ${latest.llmTtftMs}ms`}
                />
                <div
                  className="bg-sky-400 transition-all"
                  style={{ width: `${((latest.ttsTtfbMs ?? 0) / latestTotal) * 100}%` }}
                  title={`TTS TTFB: ${latest.ttsTtfbMs}ms`}
                />
              </div>
              <div className="mt-2.5 grid grid-cols-3 gap-2 text-[11px] font-mono-tabular">
                <div>
                  <span className="inline-block h-2 w-2 rounded-full bg-amber-400 mr-1" />
                  <span className="text-slate-400">EOU</span>
                  <div className="text-slate-100">{fmtMs(latest.eouDelayMs)}</div>
                </div>
                <div>
                  <span className="inline-block h-2 w-2 rounded-full bg-teal-400 mr-1" />
                  <span className="text-slate-400">TTFT</span>
                  <div className="text-slate-100">{fmtMs(latest.llmTtftMs)}</div>
                </div>
                <div>
                  <span className="inline-block h-2 w-2 rounded-full bg-sky-400 mr-1" />
                  <span className="text-slate-400">TTFB</span>
                  <div className="text-slate-100">{fmtMs(latest.ttsTtfbMs)}</div>
                </div>
              </div>
            </>
          ) : (
            <p className="text-xs text-slate-500">
              Speak one turn to populate the EOU → TTFT → TTFB waterfall.
            </p>
          )}
        </section>

        {/* p50 / p95 KPI Grid */}
        <section className="grid grid-cols-2 gap-2.5">
          <KpiCard label="EOU p50/p95" value={`${fmtMs(percentile(eouVals, 50))} / ${fmtMs(percentile(eouVals, 95))}`} />
          <KpiCard label="TTFT p50/p95" value={`${fmtMs(percentile(ttftVals, 50))} / ${fmtMs(percentile(ttftVals, 95))}`} />
          <KpiCard label="TTFB p50/p95" value={`${fmtMs(percentile(ttfbVals, 50))} / ${fmtMs(percentile(ttfbVals, 95))}`} />
          <KpiCard label="E2E p50/p95" value={`${fmtMs(percentile(e2eVals, 50))} / ${fmtMs(percentile(e2eVals, 95))}`} highlight />
          <KpiCard label="LLM Calls" value={`${llmCalls} (${llmCancelled} canc)`} />
          <KpiCard label="Int / Fallback" value={`${interruptions} / ${fallbacks}`} />
        </section>

        {/* Per-Turn History */}
        <section className="rounded-xl border border-[#202837] bg-[#11151c]">
          <div className="border-b border-[#202837] px-3 py-2 text-[11px] font-medium uppercase tracking-wider text-slate-400">
            Turn Log ({turns.length})
          </div>
          <div className="max-h-44 overflow-y-auto">
            {turns.length === 0 ? (
              <p className="px-3 py-3 text-xs text-slate-500">No turns yet.</p>
            ) : (
              <table className="w-full text-left text-[11px] font-mono-tabular">
                <thead className="sticky top-0 bg-[#11151c] text-slate-500">
                  <tr>
                    <th className="px-2.5 py-1.5 font-normal">Turn</th>
                    <th className="px-2 py-1.5 font-normal">EOU</th>
                    <th className="px-2 py-1.5 font-normal">TTFT</th>
                    <th className="px-2 py-1.5 font-normal">TTFB</th>
                    <th className="px-2 py-1.5 font-normal">E2E</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1a2230]">
                  {[...turns].reverse().map((t, idx) => (
                    <tr key={t.speechId} className="text-slate-300">
                      <td className="px-2.5 py-1.5 text-slate-500">
                        #{turns.length - idx}
                      </td>
                      <td className="px-2 py-1.5">{fmtMs(t.eouDelayMs)}</td>
                      <td className="px-2 py-1.5">{fmtMs(t.llmTtftMs)}</td>
                      <td className="px-2 py-1.5">{fmtMs(t.ttsTtfbMs)}</td>
                      <td className="px-2 py-1.5 text-teal-300">{fmtMs(t.approxE2eMs)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </section>

        {/* Event Stream */}
        <section className="rounded-xl border border-[#202837] bg-[#11151c]">
          <div className="border-b border-[#202837] px-3 py-2 text-[11px] font-medium uppercase tracking-wider text-slate-400">
            Control & Phase Events
          </div>
          <div className="max-h-40 space-y-1.5 overflow-y-auto p-3 text-[11px]">
            {events.length === 0 ? (
              <p className="text-slate-500">Listening on voxora.telemetry…</p>
            ) : (
              [...events].reverse().map((ev) => (
                <div key={ev.id} className="flex items-start gap-2">
                  <span
                    className={`mt-1 h-1.5 w-1.5 rounded-full shrink-0 ${
                      ev.tone === "accent"
                        ? "bg-teal-400"
                        : ev.tone === "warn"
                          ? "bg-amber-400"
                          : ev.tone === "danger"
                            ? "bg-rose-400"
                            : "bg-slate-500"
                    }`}
                  />
                  <span className="text-slate-300">{ev.summary}</span>
                </div>
              ))
            )}
          </div>
        </section>
      </div>
    </aside>
  );
}

function KpiCard({
  label,
  value,
  highlight = false,
}: {
  label: string;
  value: string;
  highlight?: boolean;
}) {
  return (
    <div className="rounded-lg border border-[#202837] bg-[#11151c] px-3 py-2">
      <div className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
        {label}
      </div>
      <div
        className={`mt-1 font-mono-tabular text-xs font-semibold ${
          highlight ? "text-teal-300" : "text-slate-200"
        }`}
      >
        {value}
      </div>
    </div>
  );
}
