import { describe, expect, it } from "vitest";
import { describeResponseTime } from "../status";

describe("response time badge", () => {
  it("shows the wait the candidate felt and explains the parts", () => {
    const badge = describeResponseTime({ ttfaMs: 480.4, perceivedMs: 1080.4 });
    expect(badge.label).toBe("Wait 1080ms");
    expect(badge.title).toContain("600ms");
    expect(badge.title).toContain("480ms");
  });

  it("falls back to TTFA for a server without perceived_ms, and to a dash before any turn", () => {
    expect(describeResponseTime({ ttfaMs: 480, perceivedMs: null }).label).toBe("TTFA 480ms");
    expect(describeResponseTime(null).label).toBe("Wait —");
  });
});
