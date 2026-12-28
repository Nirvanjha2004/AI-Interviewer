import { authHeaders } from "./auth";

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
  user_id?: string;
  coaching_note?: string;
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

// ── Phase 4: Coaching Notebook ──────────────────────────────────────────────

export type MemoryOp = "ADD" | "UPDATE" | "DELETE" | "IGNORE";

export interface MemoryItem {
  id: string;
  user_id: string;
  category: "weak_area" | "communication_habit" | "verified_strength";
  topic: string;
  summary: string;
  latest_score: number | null;
  times_observed: number;
  status: "active" | "resolved";
  updated_at: number;
  source_session_id: string;
}

export interface MemoryAuditEntry {
  id: number;
  session_id: string;
  op: MemoryOp;
  memory_id: string | null;
  topic: string;
  reason: string;
  before_score: number | null;
  after_score: number | null;
  message: string;
  created_at: number;
}

export interface MemoryNotebook {
  memories: MemoryItem[];
  audit: MemoryAuditEntry[];
}

export function groupMemories(memories: MemoryItem[]): {
  active: MemoryItem[];
  mastered: MemoryItem[];
} {
  return {
    active: memories.filter((m) => m.status === "active"),
    mastered: memories.filter((m) => m.status === "resolved"),
  };
}

export function formatMemoryScore(score: number | null | undefined): string {
  return score === null || score === undefined ? "n/a" : `${score}/5`;
}

export async function fetchMemoryNotebook(apiBaseUrl: string, token: string): Promise<MemoryNotebook> {
  const res = await fetch(`${apiBaseUrl}/api/memory`, { headers: await authHeaders(token) });
  if (!res.ok) throw new Error("Could not load your coaching notebook.");
  return (await res.json()) as MemoryNotebook;
}

export async function editMemory(
  apiBaseUrl: string,
  memoryId: string,
  changes: { topic?: string; summary?: string },
  token: string
): Promise<void> {
  const res = await fetch(`${apiBaseUrl}/api/memory/${encodeURIComponent(memoryId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...(await authHeaders(token)) },
    body: JSON.stringify(changes),
  });
  if (!res.ok) throw new Error("Could not edit that note.");
}

/** Drag to "Mastered" (resolved) or back onto the list (active). */
export async function setMemoryStatus(
  apiBaseUrl: string,
  memoryId: string,
  status: MemoryItem["status"],
  token: string
): Promise<MemoryItem> {
  const res = await fetch(`${apiBaseUrl}/api/memory/${encodeURIComponent(memoryId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...(await authHeaders(token)) },
    body: JSON.stringify({ status }),
  });
  if (!res.ok) throw new Error("Could not move that note.");
  return (await res.json()) as MemoryItem;
}

export async function deleteMemory(apiBaseUrl: string, memoryId: string, token: string): Promise<void> {
  const res = await fetch(`${apiBaseUrl}/api/memory/${encodeURIComponent(memoryId)}`, {
    method: "DELETE",
    headers: await authHeaders(token),
  });
  if (!res.ok) throw new Error("Could not delete that note.");
}

export async function exportMemoryNotebook(
  apiBaseUrl: string,
  token: string
): Promise<MemoryNotebook & { user: unknown }> {
  const res = await fetch(`${apiBaseUrl}/api/memory/export`, { headers: await authHeaders(token) });
  if (!res.ok) throw new Error("Could not export your notebook.");
  return (await res.json()) as MemoryNotebook & { user: unknown };
}

/** Privacy: deletes every note and the audit trail. Returns how many notes were removed. */
export async function deleteAllMemory(apiBaseUrl: string, token: string): Promise<number> {
  const res = await fetch(`${apiBaseUrl}/api/memory`, { method: "DELETE", headers: await authHeaders(token) });
  if (!res.ok) throw new Error("Could not delete your notebook.");
  return ((await res.json()) as { deleted: number }).deleted;
}

// ── Batch 3: interview history ─────────────────────────────────────────

export interface InterviewSummary {
  session_id: string;
  role_title: string;
  overall_score: number;
  recommendation: string;
  turns_evaluated: number;
  created_at: number;
}

export interface InterviewRecord extends InterviewSummary {
  scorecard: FinalScorecard;
  user_turns: string[];
}

export async function fetchInterviews(apiBaseUrl: string, token: string): Promise<InterviewSummary[]> {
  const res = await fetch(`${apiBaseUrl}/api/interviews`, { headers: await authHeaders(token) });
  if (!res.ok) throw new Error("Could not load your interviews.");
  return ((await res.json()) as { interviews: InterviewSummary[] }).interviews;
}

export async function fetchInterview(apiBaseUrl: string, sessionId: string, token: string): Promise<InterviewRecord> {
  const res = await fetch(`${apiBaseUrl}/api/interviews/${encodeURIComponent(sessionId)}`, {
    headers: await authHeaders(token),
  });
  if (!res.ok) throw new Error("Could not open that interview.");
  return (await res.json()) as InterviewRecord;
}

export async function deleteInterview(apiBaseUrl: string, sessionId: string, token: string): Promise<void> {
  const res = await fetch(`${apiBaseUrl}/api/interviews/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
    headers: await authHeaders(token),
  });
  if (!res.ok) throw new Error("Could not delete that interview.");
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
  { key: "intro", label: "Intro" },
  { key: "core_questions", label: "Core questions" },
  { key: "follow_up", label: "Follow-up" },
  { key: "wrap_up", label: "Wrap-up" },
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

/** Reload a prep sheet by id, e.g. when the interview page is refreshed. */
export async function fetchInterviewPlan(
  apiBaseUrl: string,
  planId: string,
  token?: string | null
): Promise<InterviewPlan> {
  const res = await fetch(`${apiBaseUrl}/api/sessions/${encodeURIComponent(planId)}`, {
    headers: await authHeaders(token),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(
      typeof body?.detail === "string" ? body.detail : "Could not load this prep sheet."
    );
  }
  return (await res.json()) as InterviewPlan;
}

/** Save a new order for the core questions: indexes into the plan's current list, some may be left out. */
export async function reorderPlanQuestions(
  apiBaseUrl: string,
  planId: string,
  questionOrder: number[],
  token?: string | null
): Promise<InterviewPlan> {
  const res = await fetch(`${apiBaseUrl}/api/sessions/${encodeURIComponent(planId)}/questions`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...(await authHeaders(token)) },
    body: JSON.stringify({ question_order: questionOrder }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : "Could not save the question order.");
  }
  return (await res.json()) as InterviewPlan;
}

export async function prepareInterviewPlan(params: {
  apiBaseUrl: string;
  jdText: string;
  resumeText?: string;
  resumeFile?: File | null;
  /** Logged-in users get a personalised plan; guests get a plain one. */
  token?: string | null;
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
    headers: await authHeaders(params.token),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Failed to prepare interview." }));
    throw new Error(err.detail || "Failed to prepare interview.");
  }
  return (await res.json()) as InterviewPlan;
}
