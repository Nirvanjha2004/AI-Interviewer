import { afterEach, describe, expect, it, vi } from "vitest";
import {
  deleteMemory,
  fetchMemoryNotebook,
  formatMemoryScore,
  groupMemories,
  MemoryItem,
} from "../interviewApi";

const item = (over: Partial<MemoryItem>): MemoryItem => ({
  id: "mem_1",
  user_id: "local",
  category: "weak_area",
  topic: "Rate Limiting",
  summary: "x",
  latest_score: 2,
  times_observed: 1,
  status: "active",
  updated_at: 0,
  source_session_id: "s1",
  ...over,
});

describe("Phase 4 Coaching Notebook helpers", () => {
  afterEach(() => vi.restoreAllMocks());

  it("splits memories into active weak areas and mastered topics", () => {
    const { active, mastered } = groupMemories([
      item({ id: "a" }),
      item({ id: "b", status: "resolved", latest_score: 5 }),
    ]);
    expect(active.map((m) => m.id)).toEqual(["a"]);
    expect(mastered.map((m) => m.id)).toEqual(["b"]);
  });

  it("formats scores, including missing ones", () => {
    expect(formatMemoryScore(4)).toBe("4/5");
    expect(formatMemoryScore(null)).toBe("n/a");
  });

  it("calls the owner-scoped memory endpoints", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(JSON.stringify({ memories: [], audit: [] }), { status: 200 }));

    await fetchMemoryNotebook("http://api", "alex");
    expect(fetchMock).toHaveBeenLastCalledWith("http://api/api/memory?user_id=alex");

    await deleteMemory("http://api", "mem_1", "alex");
    expect(fetchMock).toHaveBeenLastCalledWith("http://api/api/memory/mem_1?user_id=alex", {
      method: "DELETE",
    });
  });

  it("surfaces a failed delete", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 404 }));
    await expect(deleteMemory("http://api", "nope")).rejects.toThrow();
  });
});
