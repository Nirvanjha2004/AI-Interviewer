// Error states: is the backend reachable, and what went wrong with the microphone.

export async function checkBackend(apiBaseUrl: string, timeoutMs = 3000): Promise<boolean> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(`${apiBaseUrl}/health`, { signal: ctrl.signal });
    return res.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

export function describeMicError(err: unknown): string {
  const name = err instanceof Error ? err.name : "";
  switch (name) {
    case "NotAllowedError":
    case "SecurityError":
      return "Microphone access is blocked. Allow it from the lock icon in the address bar and start again, or type your answers below.";
    case "NotFoundError":
    case "OverconstrainedError":
      return "No microphone found. Plug one in and start again, or type your answers below.";
    case "NotReadableError":
      return "Your microphone is busy in another app. Close it and start again, or type your answers below.";
    default:
      return "Microphone unavailable. Type your answers in the box below the call instead.";
  }
}

/** The silence the candidate sat through: end-of-turn wait + time to first audio (TTFA). */
export function describeResponseTime(
  metrics: { ttfaMs: number; perceivedMs: number | null } | null
): { label: string; title: string } {
  if (!metrics) {
    return { label: "Wait —", title: "Silence between your last word and the interviewer's reply" };
  }
  const ttfa = Math.round(metrics.ttfaMs);
  if (metrics.perceivedMs === null) {
    return { label: `TTFA ${ttfa}ms`, title: "Time to first audio" };
  }
  const total = Math.round(metrics.perceivedMs);
  return {
    label: `Wait ${total}ms`,
    title: `${total - ttfa}ms to be sure you finished + ${ttfa}ms to first audio (TTFA)`,
  };
}
