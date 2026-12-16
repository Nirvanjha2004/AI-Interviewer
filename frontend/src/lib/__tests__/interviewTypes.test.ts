import { describe, expect, it } from "vitest";
import {
  buildInterviewWsUrl,
  INTERVIEW_STAGES,
  stageIndexOf,
} from "../interviewApi";

describe("Phase 2 frontend interview helpers", () => {
  it("appends plan_id cleanly to the WebSocket URL when a prep sheet is active", () => {
    expect(buildInterviewWsUrl("ws://localhost:8000/ws/interview", null)).toBe(
      "ws://localhost:8000/ws/interview"
    );
    expect(
      buildInterviewWsUrl("ws://localhost:8000/ws/interview", "plan-abc-123")
    ).toBe("ws://localhost:8000/ws/interview?plan_id=plan-abc-123");
  });

  it("orders the four interview stages consistently", () => {
    expect(INTERVIEW_STAGES.map((s) => s.key)).toEqual([
      "intro",
      "core_questions",
      "follow_up",
      "wrap_up",
    ]);
    expect(stageIndexOf("intro")).toBe(0);
    expect(stageIndexOf("follow_up")).toBe(2);
    expect(stageIndexOf("wrap_up")).toBe(3);
  });
});
