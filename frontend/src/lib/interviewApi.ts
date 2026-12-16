export type InterviewStageKey =
  | "intro"
  | "core_questions"
  | "follow_up"
  | "wrap_up";

export interface CoreQuestion {
  topic: string;
  question: string;
  rubric_bullets: string[];
  resume_anchor?: string | null;
}

export interface InterviewPlan {
  plan_id: string;
  role_title: string;
  candidate_name: string;
  resume_highlights: string[];
  jd_skills: string[];
  core_questions: CoreQuestion[];
}

export interface TurnEvaluation {
  turn_id: number;
  stage: InterviewStageKey;
  topic: string;
  technical_depth: number;
  clarity: number;
  role_alignment: number;
  evidence_from_resume: boolean;
  prompt_injection_detected: boolean;
  detected_weak_area?: string | null;
  needs_probe: boolean;
  whisper_to_interviewer: string;
}

export interface FinalScorecard {
  role_title: string;
  candidate_name: string;
  turns_evaluated: number;
  avg_technical_depth: number;
  avg_clarity: number;
  avg_role_alignment: number;
  overall_score: number;
  strengths: string[];
  weak_areas: string[];
  recommendation: string;
  turn_evaluations: TurnEvaluation[];
}

export interface LLMCallTelemetry {
  session_id: string;
  turn_id: number;
  agent_role: string;
  provider: string;
  model: string;
  ttft_ms: number;
  total_ms: number;
  tokens_in: number;
  tokens_out: number;
  retries: number;
  fallback_used: boolean;
  cancelled: boolean;
  cost_usd: number;
}

export function formatUsdCost(usd: number): string {
  return `$${Math.max(0, usd).toFixed(4)}`;
}

export function summarizeGatewayCalls(calls: LLMCallTelemetry[]): {
  totalTokens: number;
  totalCostUsd: number;
  fallbackCount: number;
  totalRetries: number;
  lastProvider: string;
} {
  let totalTokens = 0;
  let totalCostUsd = 0;
  let fallbackCount = 0;
  let totalRetries = 0;

  for (const c of calls) {
    totalTokens += c.tokens_in + c.tokens_out;
    totalCostUsd += c.cost_usd;
    if (c.fallback_used) fallbackCount += 1;
    totalRetries += c.retries;
  }

  return {
    totalTokens,
    totalCostUsd,
    fallbackCount,
    totalRetries,
    lastProvider: calls.length > 0 ? calls[calls.length - 1].provider : "primary",
  };
}

export async function toggleGatewayChaos(
  apiBaseUrl: string,
  primaryOutage: boolean
): Promise<boolean> {
  const res = await fetch(`${apiBaseUrl}/api/gateway/chaos`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ primary_outage: primaryOutage }),
  });
  if (!res.ok) {
    throw new Error("Failed to toggle chaos outage mode.");
  }
  const body = (await res.json()) as { primary_outage: boolean };
  return body.primary_outage;
}

export const INTERVIEW_STAGES: { key: InterviewStageKey; label: string }[] = [
  { key: "intro", label: "1. Intro" },
  { key: "core_questions", label: "2. Core Questions" },
  { key: "follow_up", label: "3. Follow-Up" },
  { key: "wrap_up", label: "4. Wrap-Up" },
];

export function stageIndexOf(stage: InterviewStageKey): number {
  const idx = INTERVIEW_STAGES.findIndex((s) => s.key === stage);
  return idx === -1 ? 0 : idx;
}

export function buildInterviewWsUrl(
  baseWsUrl: string,
  planId: string | null
): string {
  if (!planId) return baseWsUrl;
  const sep = baseWsUrl.includes("?") ? "&" : "?";
  return `${baseWsUrl}${sep}plan_id=${encodeURIComponent(planId)}`;
}

export async function prepareInterviewPlan(params: {
  apiBaseUrl: string;
  jdText: string;
  resumeText?: string;
  resumeFile?: File | null;
}): Promise<InterviewPlan> {
  const form = new FormData();
  form.append("jd_text", params.jdText);
  if (params.resumeFile) {
    form.append("resume_file", params.resumeFile);
  } else if (params.resumeText) {
    form.append("resume_text", params.resumeText);
  }

  const res = await fetch(`${params.apiBaseUrl}/api/sessions/prepare`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to prepare interview." }));
    throw new Error(err.detail || "Failed to prepare interview.");
  }
  return (await res.json()) as InterviewPlan;
}
