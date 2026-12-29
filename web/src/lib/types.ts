export type InterviewPhase =
  | "icebreaker"
  | "project_deep_dive"
  | "ml_fundamentals"
  | "wrap_up"
  | "completed";

export type Difficulty = "foundational" | "intermediate" | "advanced";

export interface TrackPreset {
  id: string;
  label: string;
  role: string;
  focus: string;
  tagline: string;
  topics: string[];
}

export const TRACK_PRESETS: TrackPreset[] = [
  {
    id: "applied-llm",
    label: "Applied LLM & RAG",
    role: "AI/ML Engineer (Applied LLM)",
    focus: "RAG pipelines, retrieval/reranking, evaluation harnesses, hallucination & prompt/agent reliability",
    tagline: "Hybrid search, rerankers, evals, and agent latency.",
    topics: ["FAISS / HNSW", "LLM-as-Judge", "Context Windows", "Latency"],
  },
  {
    id: "ml-systems",
    label: "ML Systems & Inference",
    role: "ML Systems Engineer",
    focus: "Inference optimization, KV cache, quantization, batching, serving architecture, drift monitoring",
    tagline: "Serving throughput, quantization, and production SLAs.",
    topics: ["KV Cache", "INT4/FP16", "vLLM / ONNX", "Monitoring"],
  },
  {
    id: "core-ml",
    label: "Core ML & Deep Learning",
    role: "AI/ML Engineer",
    focus: "Bias-variance, regularization, optimization, transformers, fine-tuning (LoRA/QLoRA), data leakage",
    tagline: "Foundations, modeling rigor, and math intuition.",
    topics: ["Bias-Variance", "LoRA / DPO", "Attention", "Splits"],
  },
  {
    id: "cv-multimodal",
    label: "Computer Vision",
    role: "Computer Vision Engineer",
    focus: "Detection/segmentation tradeoffs, augmentation, ViTs, calibration, edge deployment, evaluation mAP",
    tagline: "Vision backbones, dataset shifts, and edge constraints.",
    topics: ["mAP / IoU", "ViT / CNN", "Calibration", "Edge FP16"],
  },
];

export const PHASE_STEPS: { id: InterviewPhase; label: string }[] = [
  { id: "icebreaker", label: "Icebreaker" },
  { id: "project_deep_dive", label: "Deep-Dive" },
  { id: "ml_fundamentals", label: "Fundamentals" },
  { id: "wrap_up", label: "Wrap-Up" },
];

export interface TranscriptEntry {
  id: string;
  role: "candidate" | "interviewer";
  text: string;
  phase: InterviewPhase;
  ts: string;
}

export interface TurnLatency {
  speechId: string;
  ts: string;
  eouDelayMs: number | null;
  transcriptionDelayMs: number | null;
  hookDelayMs: number | null;
  llmTtftMs: number | null;
  llmDurationMs: number | null;
  promptTokens: number | null;
  completionTokens: number | null;
  llmLabel: string | null;
  llmCancelled: boolean;
  ttsTtfbMs: number | null;
  ttsDurationS: number | null;
  ttsCancelled: boolean;
  approxE2eMs: number | null;
}

export interface TelemetryEventLog {
  id: string;
  ts: string;
  type: string;
  summary: string;
  tone: "neutral" | "accent" | "warn" | "danger";
}

export interface ParsedResumeInfo {
  candidate_name?: string;
  source?: string;
  project_names?: string[];
  skills?: string[];
  keyterms_added?: string[];
  probe_topics?: string[];
}

export interface RubricCriterion {
  name: string;
  score: number;
  rationale: string;
  evidence_quotes: string[];
  improvement_tip: string;
}

export interface QuoteVerification {
  total_quotes: number;
  verified_quotes: number;
  verified_ratio: number;
  unverified_quotes: string[];
}

export interface LatencySummary {
  session_id?: string;
  llm_calls?: number;
  llm_cancelled_calls?: number;
  llm_prompt_tokens_total?: number;
  llm_completion_tokens_total?: number;
  tts_calls?: number;
  tts_cancelled_calls?: number;
  stt_audio_s_total?: number;
  fallback_events?: number;
  interruptions?: number;
  eou_ms?: { p50: number | null; p95: number | null };
  transcription_ms?: { p50: number | null; p95: number | null };
  llm_ttft_ms?: { p50: number | null; p95: number | null };
  tts_ttfb_ms?: { p50: number | null; p95: number | null };
  approx_e2e_ms?: { p50: number | null; p95: number | null };
}

export interface InterviewScorecard {
  overall_score: number;
  hire_signal: string;
  summary: string;
  criteria: RubricCriterion[];
  top_strengths: string[];
  priority_gaps: string[];
  suggested_next_drill: string;
  quote_verification: QuoteVerification;
  metadata: {
    graded_at?: string;
    grader_provider?: string;
    grader_model?: string;
    latency_summary?: LatencySummary;
    interview?: {
      role?: string;
      phase_history?: string[];
      final_difficulty?: string;
      total_candidate_turns?: number;
      topics_covered?: string[];
      project_summary?: string;
    };
  };
}

export function percentile(values: number[], pct: number): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const idx = (sorted.length - 1) * (pct / 100);
  const lo = Math.floor(idx);
  const hi = Math.ceil(idx);
  if (lo === hi) return Math.round(sorted[lo] * 10) / 10;
  return Math.round((sorted[lo] * (1 - (idx - lo)) + sorted[hi] * (idx - lo)) * 10) / 10;
}

export function formatCriterionTitle(name: string): string {
  return name
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function scorecardToMarkdown(sc: InterviewScorecard): string {
  const qv = sc.quote_verification;
  const lines: string[] = [
    "# Voxora Interview Scorecard",
    "",
    `- **Overall Score:** ${sc.overall_score.toFixed(1)} / 5.0`,
    `- **Hire Signal:** \`${sc.hire_signal}\``,
    `- **Grader:** \`${sc.metadata.grader_provider ?? "unknown"}/${sc.metadata.grader_model ?? "unknown"}\``,
    `- **Quote Verification:** ${qv.verified_quotes}/${qv.total_quotes} verified (${Math.round(qv.verified_ratio * 100)}%)`,
    "",
    "## Summary",
    sc.summary,
    "",
    "## Rubric Breakdown",
    "",
  ];
  for (const c of sc.criteria) {
    lines.push(`### ${formatCriterionTitle(c.name)} — ${c.score}/5`);
    lines.push(`- **Rationale:** ${c.rationale}`);
    if (c.evidence_quotes.length > 0) {
      lines.push(`- **Evidence:** ${c.evidence_quotes.map((q) => `"${q}"`).join("; ")}`);
    }
    lines.push(`- **Next step:** ${c.improvement_tip}`);
    lines.push("");
  }
  if (sc.top_strengths.length > 0) {
    lines.push("## Top Strengths", ...sc.top_strengths.map((s) => `- ${s}`), "");
  }
  if (sc.priority_gaps.length > 0) {
    lines.push("## Priority Gaps", ...sc.priority_gaps.map((g) => `- ${g}`), "");
  }
  lines.push("## Suggested Next Drill", sc.suggested_next_drill, "");
  return lines.join("\n");
}
