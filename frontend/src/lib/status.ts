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
