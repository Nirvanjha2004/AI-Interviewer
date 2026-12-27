import { afterEach, describe, expect, it, vi } from "vitest";
import { checkBackend, describeMicError } from "../status";
import { InterviewWSClient } from "../wsClient";
import { deleteInterview, fetchInterview, fetchInterviews } from "../interviewApi";

describe("backend health check", () => {
  afterEach(() => vi.restoreAllMocks());

  it("is up when /health answers ok", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 200 }));
    expect(await checkBackend("http://api")).toBe(true);
    expect(f.mock.calls[0][0]).toBe("http://api/health");
  });

  it("is down when the request fails or errors", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("Failed to fetch"));
    expect(await checkBackend("http://api")).toBe(false);
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response("", { status: 502 }));
    expect(await checkBackend("http://api")).toBe(false);
  });
});

describe("microphone errors", () => {
  const err = (name: string) => Object.assign(new Error(name), { name });

  it("explains a blocked permission and how to fix it", () => {
    expect(describeMicError(err("NotAllowedError"))).toMatch(/blocked/i);
  });
  it("explains a missing or busy microphone", () => {
    expect(describeMicError(err("NotFoundError"))).toMatch(/no microphone/i);
    expect(describeMicError(err("NotReadableError"))).toMatch(/another app/i);
  });
  it("falls back to typing for anything else", () => {
    expect(describeMicError(new Error("weird"))).toMatch(/type your answers/i);
  });
});

class FakeSocket {
  static last: FakeSocket;
  readyState = 1;
  binaryType = "";
  sent: unknown[] = [];
  onopen?: () => void;
  onclose?: () => void;
  onerror?: () => void;
  onmessage?: (m: { data: unknown }) => void;
  constructor(public url: string) {
    FakeSocket.last = this;
  }
  send(d: unknown) {
    this.sent.push(d);
  }
  close() {
    this.onclose?.();
  }
}

describe("websocket client", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("reports a dropped call as lost, but not a call the user ended", () => {
    vi.stubGlobal("WebSocket", Object.assign(FakeSocket, { OPEN: 1 }));
    const states: string[] = [];
    const client = new InterviewWSClient("ws://x", () => undefined, (s) => states.push(s));

    client.connect();
    FakeSocket.last.onopen?.();
    FakeSocket.last.onclose?.(); // server went away
    expect(states.at(-1)).toBe("lost");

    client.connect();
    FakeSocket.last.onopen?.();
    client.disconnect();
    expect(states.at(-1)).toBe("disconnected");
  });
});

describe("interview history API", () => {
  afterEach(() => vi.restoreAllMocks());

  it("lists, opens and deletes saved interviews with the login token", async () => {
    const f = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => new Response(JSON.stringify({ interviews: [] }), { status: 200 }));
    await fetchInterviews("http://api", "tok");
    expect(f).toHaveBeenLastCalledWith("http://api/api/interviews", { headers: { Authorization: "Bearer tok" } });
    await fetchInterview("http://api", "s 1", "tok");
    expect(f.mock.lastCall?.[0]).toBe("http://api/api/interviews/s%201");
    await deleteInterview("http://api", "s1", "tok");
    expect(f).toHaveBeenLastCalledWith("http://api/api/interviews/s1", {
      method: "DELETE",
      headers: { Authorization: "Bearer tok" },
    });
  });
});

import { formatWhen } from "../../components/InterviewHistory";

describe("history timestamps", () => {
  const now = Date.UTC(2026, 11, 24, 12, 0, 0);
  it("reads like a person would say it", () => {
    expect(formatWhen(now / 1000 - 10, now)).toBe("just now");
    expect(formatWhen(now / 1000 - 5 * 60, now)).toBe("5 min ago");
    expect(formatWhen(now / 1000 - 3 * 3600, now)).toBe("3 h ago");
    expect(formatWhen(now / 1000 - 9 * 86400, now)).not.toMatch(/ago/);
  });
});
