import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { authHeaders, clerkSessionToken, fetchMe, login, logout, setClerkTokenGetter, signup, tokenStore } from "../auth";

const ok = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });

describe("Callback accounts", () => {
  beforeEach(() => tokenStore.clear());
  afterEach(() => vi.restoreAllMocks());

  it("builds a bearer header only when logged in", async () => {
    expect(await authHeaders(null)).toEqual({});
    expect(await authHeaders("abc")).toEqual({ Authorization: "Bearer abc" });
  });

  it("asks Clerk for a fresh token on every request", async () => {
    let n = 0;
    setClerkTokenGetter(async () => `jwt-${++n}`);
    const session = clerkSessionToken("user_1");
    expect(await authHeaders(session)).toEqual({ Authorization: "Bearer jwt-1" });
    expect(await authHeaders(session)).toEqual({ Authorization: "Bearer jwt-2" });

    // Signed out or Clerk failing: no header, so the request is a guest one.
    setClerkTokenGetter(async () => null);
    expect(await authHeaders(session)).toEqual({});
    setClerkTokenGetter(() => Promise.reject(new Error("offline")));
    expect(await authHeaders(session)).toEqual({});
    setClerkTokenGetter(null);
  });

  it("remembers the token between page loads", () => {
    expect(tokenStore.get()).toBeNull();
    tokenStore.set("t-1");
    expect(tokenStore.get()).toBe("t-1");
    tokenStore.clear();
    expect(tokenStore.get()).toBeNull();
  });

  it("signs up and logs in with JSON credentials", async () => {
    const session = { token: "tok", user: { id: "usr_1", email: "a@b.co", created_at: 1 } };
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async () => ok(session));

    expect(await signup("http://api", "a@b.co", "longenough1")).toEqual(session);
    expect(fetchMock).toHaveBeenLastCalledWith("http://api/api/auth/signup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: "a@b.co", password: "longenough1" }),
    });

    await login("http://api", "a@b.co", "longenough1");
    expect(fetchMock.mock.lastCall?.[0]).toBe("http://api/api/auth/login");
  });

  it("shows the server's reason when sign-up or login fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ detail: "An account with this email already exists." }), { status: 409 })
    );
    await expect(signup("http://api", "a@b.co", "longenough1")).rejects.toThrow("already exists");
  });

  it("treats an expired token as logged out", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 401 }));
    expect(await fetchMe("http://api", "old")).toBeNull();
  });

  it("logs out with the bearer token", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ ok: true }));
    await logout("http://api", "tok");
    expect(fetchMock).toHaveBeenLastCalledWith("http://api/api/auth/logout", {
      method: "POST",
      headers: { Authorization: "Bearer tok" },
    });
  });
});
