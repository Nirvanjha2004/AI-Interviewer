import { describe, expect, it } from "vitest";
import { formatElapsed, scoreTone, verdictDetail, verdictOf, verdictTone } from "../format";

describe("UI helpers", () => {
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

  it("colours verdicts: hire is good, incomplete a warning, the rest bad", () => {
    expect(verdictTone("Strong Hire — great")).toBe("good");
    expect(verdictTone("Lean Hire — ok")).toBe("good");
    expect(verdictTone("No Hire — gaps")).toBe("bad");
    expect(verdictTone("Incomplete — too short")).toBe("warn");
    expect(verdictTone("Needs More Practice — depth")).toBe("bad");
  });

  it("colours rubric scores", () => {
    expect(scoreTone(4.5)).toBe("good");
    expect(scoreTone(3)).toBe("warn");
    expect(scoreTone(2)).toBe("bad");
  });
});
