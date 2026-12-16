import { describe, expect, it } from "vitest";
import {
  formatUsdCost,
  LLMCallTelemetry,
  summarizeGatewayCalls,
} from "../interviewApi";

describe("Phase 3 Gateway Telemetry helpers", () => {
  it("formats fractional USD costs cleanly for live display", () => {
    expect(formatUsdCost(0)).toBe("$0.0000");
    expect(formatUsdCost(0.000546)).toBe("$0.0005");
    expect(formatUsdCost(0.024)).toBe("$0.0240");
  });

  it("aggregates tokens, fallbacks, retries, and USD cost across LLM calls", () => {
    const calls: LLMCallTelemetry[] = [
      {
        session_id: "s1",
        turn_id: 1,
        agent_role: "interviewer",
        provider: "primary",
        model: "mock-primary",
        ttft_ms: 42,
        total_ms: 120,
        tokens_in: 120,
        tokens_out: 30,
        retries: 0,
        fallback_used: false,
        cancelled: false,
        cost_usd: 0.000036,
      },
      {
        session_id: "s1",
        turn_id: 2,
        agent_role: "interviewer",
        provider: "fallback",
        model: "mock-fallback",
        ttft_ms: 55,
        total_ms: 140,
        tokens_in: 150,
        tokens_out: 40,
        retries: 1,
        fallback_used: true,
        cancelled: false,
        cost_usd: 0.000031,
      },
    ];

    const summary = summarizeGatewayCalls(calls);
    expect(summary.totalTokens).toBe(340);
    expect(summary.fallbackCount).toBe(1);
    expect(summary.totalRetries).toBe(1);
    expect(summary.lastProvider).toBe("fallback");
    expect(summary.totalCostUsd).toBeCloseTo(0.000067, 6);
  });
});
