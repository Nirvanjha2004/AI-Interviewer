// Small display helpers shared by the pages.

/** The REC timer: whole seconds as mm:ss. */
export function formatElapsed(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const mm = String(Math.floor(s / 60)).padStart(2, "0");
  const ss = String(s % 60).padStart(2, "0");
  return `${mm}:${ss}`;
}

/** "just now", "5 min ago", "3 h ago", then a date. */
export function formatWhen(epochSeconds: number, now: number = Date.now()): string {
  const diffMin = Math.round((now - epochSeconds * 1000) / 60000);
  if (diffMin < 1) return "just now";
  if (diffMin < 60) return `${diffMin} min ago`;
  if (diffMin < 60 * 24) return `${Math.round(diffMin / 60)} h ago`;
  return new Date(epochSeconds * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

/** "Dec 28, 2026". */
export function formatDate(epochSeconds: number): string {
  return new Date(epochSeconds * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

/** The scorer writes "Lean Hire — why". The verdict is the part before the dash. */
export function verdictOf(recommendation: string): string {
  return recommendation.split(/\s[—-]\s/)[0] || recommendation;
}

export function verdictDetail(recommendation: string): string {
  return recommendation.split(/\s[—-]\s/).slice(1).join(" — ");
}

export type Tone = "good" | "warn" | "bad";

/** Colour for a verdict: hire is good, incomplete is a warning, needs-practice is bad. */
export function verdictTone(recommendation: string): Tone {
  const v = verdictOf(recommendation).toLowerCase();
  if (v.includes("hire") && !/\bno\b/.test(v)) return "good";
  if (v.includes("incomplete")) return "warn";
  return "bad";
}

/** Colour for a 0–5 rubric score. */
export function scoreTone(score: number): Tone {
  if (score >= 4) return "good";
  if (score >= 3) return "warn";
  return "bad";
}

export function greeting(date: Date = new Date()): string {
  const h = date.getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}
