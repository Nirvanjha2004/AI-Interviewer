// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SessionProvider } from "../lib/session";
import { routes } from "../routes";

// The router builds a Node Request with jsdom's AbortSignal, which Node rejects. Tests only: drop the signal.
const NodeRequest = globalThis.Request;
globalThis.Request = class extends NodeRequest {
  constructor(input: RequestInfo | URL, init?: RequestInit) {
    const { signal: _signal, ...rest } = init ?? {};
    super(input, rest);
  }
} as typeof Request;

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

const PLAN = {
  plan_id: "p1",
  role_title: "Senior Backend Engineer",
  candidate_name: "Alex",
  resume_highlights: [],
  jd_skills: ["Python"],
  core_questions: [{ topic: "Redis", question: "How did you cache?", rubric_bullets: [] }],
};

/** fetch stub: /health is up, everything else answers from `handler`. */
function stubFetch(handler: (url: string, init?: RequestInit) => Response | undefined) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (url.endsWith("/health")) return json({ status: "ok" });
    return handler(url, init) ?? json({ detail: "not stubbed" }, 500);
  });
}

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <SessionProvider apiBaseUrl="http://api">
      <RouterProvider router={router} />
    </SessionProvider>
  );
  return router;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("pages", () => {
  it("home links to the prepare page", async () => {
    stubFetch(() => undefined);
    renderAt("/");
    expect(await screen.findByRole("heading", { name: /Rehearse out loud/ })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Start a mock interview" }).getAttribute("href")).toBe("/prepare");
  });

  it("dashboard asks a guest to log in", async () => {
    stubFetch(() => undefined);
    renderAt("/dashboard");
    expect(await screen.findByRole("heading", { name: "Your progress lives here." })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Create an account" }));
    expect(await screen.findByRole("heading", { name: "Create your account" })).toBeTruthy();
  });

  it("interview page reloads its prep sheet by id after a refresh", async () => {
    const f = stubFetch((url) => (url.endsWith("/api/sessions/p1") ? json(PLAN) : undefined));
    renderAt("/interview/p1");
    expect(await screen.findByRole("heading", { name: "Senior Backend Engineer" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Start interview/ })).toBeTruthy();
    expect(f.mock.calls.some(([u]) => String(u).endsWith("/api/sessions/p1"))).toBe(true);
  });

  it("an expired prep sheet says so and links to a new one", async () => {
    stubFetch((url) =>
      url.endsWith("/api/sessions/old") ? json({ detail: "This prep sheet has expired. Please make a new one." }, 404) : undefined
    );
    renderAt("/interview/old");
    expect(await screen.findByRole("heading", { name: "This room is closed." })).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("expired");
    expect(screen.getByRole("link", { name: "Make a new prep sheet" }).getAttribute("href")).toBe("/prepare");
  });

  it("prepare hands the new plan to the interview page without fetching it again", async () => {
    const f = stubFetch((url, init) => (url.endsWith("/api/sessions/prepare") && init?.method === "POST" ? json(PLAN) : undefined));
    const router = renderAt("/prepare");

    fireEvent.click(await screen.findByRole("button", { name: "Try a sample" }));
    fireEvent.click(screen.getByRole("button", { name: "Generate prep sheet" }));
    fireEvent.click(await screen.findByRole("button", { name: /Start interview/ }));

    expect(await screen.findByRole("heading", { name: "Senior Backend Engineer" })).toBeTruthy();
    expect(router.state.location.pathname).toBe("/interview/p1");
    // Order unchanged: no reorder call, and the room doesn't fetch the plan again.
    expect(f.mock.calls.some(([u]) => String(u).includes("/api/sessions/p1"))).toBe(false);
  });

  it("a reordered prep sheet is saved before the interview starts", async () => {
    const TWO = { ...PLAN, core_questions: [PLAN.core_questions[0], { topic: "Kafka", question: "How did you stream?", rubric_bullets: [] }] };
    const f = stubFetch((url, init) => {
      if (url.endsWith("/api/sessions/prepare") && init?.method === "POST") return json(TWO);
      if (url.endsWith("/api/sessions/p1/questions") && init?.method === "PATCH") {
        return json({ ...TWO, core_questions: [TWO.core_questions[1], TWO.core_questions[0]] });
      }
      return undefined;
    });
    const router = renderAt("/prepare");

    fireEvent.click(await screen.findByRole("button", { name: "Try a sample" }));
    fireEvent.click(screen.getByRole("button", { name: "Generate prep sheet" }));
    fireEvent.click(await screen.findByRole("button", { name: "Move up: Kafka" }));
    fireEvent.click(screen.getByRole("button", { name: /Start interview/ }));

    expect(await screen.findByRole("heading", { name: "Senior Backend Engineer" })).toBeTruthy();
    expect(router.state.location.pathname).toBe("/interview/p1");
    const patch = f.mock.calls.find(([u]) => String(u).endsWith("/api/sessions/p1/questions"));
    expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ question_order: [1, 0] });
  });

  it("sign-in page offers a guest path", async () => {
    stubFetch(() => undefined);
    renderAt("/sign-in");
    expect(await screen.findByRole("heading", { name: "Sign in to keep your progress." })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Practise as a guest" }).getAttribute("href")).toBe("/prepare");
  });

  it("freeform call needs no prep sheet", async () => {
    stubFetch(() => undefined);
    renderAt("/interview");
    expect(await screen.findByRole("heading", { name: "Freeform practice" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Start freeform call/ })).toBeTruthy();
  });

  it("an unknown address shows a 404 page", async () => {
    stubFetch(() => undefined);
    renderAt("/nowhere");
    expect(await screen.findByRole("heading", { name: "No page here." })).toBeTruthy();
  });
});
