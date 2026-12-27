import { afterEach, describe, expect, it, vi } from "vitest";
import {
  deleteAllMemory,
  deleteMemory,
  exportMemoryNotebook,
  fetchMemoryNotebook,
  formatMemoryScore,
  groupMemories,
  MemoryItem,
} from "../interviewApi";

const item = (over: Partial<MemoryItem>): MemoryItem => ({
  id: "mem_1",
  user_id: "usr_1",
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

  it("calls the memory endpoints with the login token, never a user_id", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(JSON.stringify({ memories: [], audit: [] }), { status: 200 }));

    await fetchMemoryNotebook("http://api", "tok");
    expect(fetchMock).toHaveBeenLastCalledWith("http://api/api/memory", {
      headers: { Authorization: "Bearer tok" },
    });

    await deleteMemory("http://api", "mem_1", "tok");
    expect(fetchMock).toHaveBeenLastCalledWith("http://api/api/memory/mem_1", {
      method: "DELETE",
      headers: { Authorization: "Bearer tok" },
    });
  });

  it("exports and wipes the whole notebook", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ user: {}, memories: [], audit: [] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ deleted: 3 }), { status: 200 }));

    const exported = await exportMemoryNotebook("http://api", "tok");
    expect(exported).toHaveProperty("memories");
    expect(fetchMock.mock.calls[0][0]).toBe("http://api/api/memory/export");

    expect(await deleteAllMemory("http://api", "tok")).toBe(3);
    expect(fetchMock).toHaveBeenLastCalledWith("http://api/api/memory", {
      method: "DELETE",
      headers: { Authorization: "Bearer tok" },
    });
  });

  it("surfaces a failed delete", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 404 }));
    await expect(deleteMemory("http://api", "nope", "tok")).rejects.toThrow();
  });
});
