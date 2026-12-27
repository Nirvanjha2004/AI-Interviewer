import { describe, expect, it } from "vitest";
import { ringTone } from "../../components/ScoreRing";
import { formatElapsed } from "../../components/RoomStage";
import { verdictDetail, verdictOf } from "../../components/LiveScoreDrawer";

describe("Phase 6 UI helpers", () => {
  it("formats the REC timer as mm:ss", () => {
    expect(formatElapsed(0)).toBe("00:00");
    expect(formatElapsed(75.9)).toBe("01:15");
    expect(formatElapsed(3600)).toBe("60:00");
    expect(formatElapsed(-5)).toBe("00:00");
  });

  it("splits the scorer recommendation into verdict + detail", () => {
    const rec = "Lean Hire — solid fundamentals; sharpen measurable trade-offs.";
    expect(verdictOf(rec)).toBe("Lean Hire");
    expect(verdictDetail(rec)).toBe("solid fundamentals; sharpen measurable trade-offs.");
    expect(verdictOf("Incomplete")).toBe("Incomplete");
    expect(verdictDetail("Incomplete")).toBe("");
  });

  it("colours the score ring by how good the score is", () => {
    expect(ringTone(0.94)).toBe("high");
    expect(ringTone(0.6)).toBe("mid");
    expect(ringTone(0.3)).toBe("low");
  });
});

import { clampSplit, SPLIT_MAX, SPLIT_MIN } from "../../components/RoomStage";

describe("compare slider", () => {
  it("keeps the divider inside the usable range", () => {
    expect(clampSplit(50)).toBe(50);
    expect(clampSplit(0)).toBe(SPLIT_MIN);
    expect(clampSplit(140)).toBe(SPLIT_MAX);
  });
});
