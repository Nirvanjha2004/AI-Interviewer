// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ClerkSessionProvider } from "../lib/clerkSession";
import { routes } from "../routes";

// Clerk itself is replaced: the test decides who is signed in and what token Clerk hands out.
const clerk = vi.hoisted(() => ({
  signedIn: true,
  getToken: async () => "jwt-from-clerk",
  openSignIn: () => undefined,
  openSignUp: () => undefined,
  signOut: async () => undefined,
  openUserProfile: () => undefined,
}));

vi.mock("@clerk/react", () => ({
  useAuth: () => ({
    isLoaded: true,
    isSignedIn: clerk.signedIn,
    userId: clerk.signedIn ? "user_1" : null,
    getToken: clerk.getToken,
  }),
  useUser: () => ({
    user: clerk.signedIn
      ? { primaryEmailAddress: { emailAddress: "alex@example.com" }, createdAt: new Date(0) }
      : null,
  }),
  useClerk: () => clerk,
  UserButton: () => <button type="button">Account</button>,
}));

const NodeRequest = globalThis.Request;
globalThis.Request = class extends NodeRequest {
  constructor(input: RequestInfo | URL, init?: RequestInit) {
    const { signal: _signal, ...rest } = init ?? {};
    super(input, rest);
  }
} as typeof Request;

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

function renderAt(path: string) {
  const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    if (url.endsWith("/health")) return json({ status: "ok" });
    if (url.endsWith("/api/interviews")) return json({ interviews: [] });
    if (url.endsWith("/api/memory")) return json({ memories: [], audit: [] });
    return json({ detail: "not stubbed" }, 500);
  });
  render(
    <ClerkSessionProvider apiBaseUrl="http://api">
      <RouterProvider router={createMemoryRouter(routes, { initialEntries: [path] })} />
    </ClerkSessionProvider>
  );
  return fetchSpy;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  clerk.signedIn = true;
});

describe("Clerk login", () => {
  it("a signed-in user sees the dashboard, and requests carry Clerk's token", async () => {
    const f = renderAt("/dashboard");
    expect(await screen.findByLabelText("My interviews")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Account menu" })).toBeTruthy();

    await waitFor(() => {
      const call = f.mock.calls.find(([u]) => String(u).endsWith("/api/interviews"));
      expect(new Headers(call?.[1]?.headers).get("Authorization")).toBe("Bearer jwt-from-clerk");
    });
  });

  it("a guest's Sign in button opens Clerk's sign-in", async () => {
    clerk.signedIn = false;
    const open = vi.spyOn(clerk, "openSignIn");
    renderAt("/dashboard");
    fireEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    expect(open).toHaveBeenCalledTimes(1);
    // The app bar links to the sign-in page instead.
    expect(screen.getByRole("link", { name: "Sign in" }).getAttribute("href")).toBe("/sign-in");
  });

  it("the sign-in page continues with Google through Clerk", async () => {
    clerk.signedIn = false;
    const open = vi.spyOn(clerk, "openSignIn");
    renderAt("/sign-in");
    fireEvent.click(await screen.findByRole("button", { name: /Continue with Google/ }));
    expect(open).toHaveBeenCalled();
  });
});
