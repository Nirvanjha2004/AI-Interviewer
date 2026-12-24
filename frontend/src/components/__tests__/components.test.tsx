// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthDialog } from "../AuthDialog";
import { InterviewHistory } from "../InterviewHistory";
import { MemoryProfilePanel } from "../MemoryProfilePanel";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("AuthDialog", () => {
  it("signs up and hands the session back", async () => {
    const session = { token: "t", user: { id: "u", email: "a@b.co", created_at: 0 } };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json(session));
    const onAuthed = vi.fn();
    render(<AuthDialog apiBaseUrl="http://api" onClose={() => undefined} onAuthed={onAuthed} />);

    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "a@b.co" } });
    fireEvent.change(screen.getByLabelText(/Password/), { target: { value: "longenough1" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(onAuthed).toHaveBeenCalledWith(session));
  });

  it("shows the server's error and can switch to log in", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ detail: "Wrong email or password." }, 401));
    render(<AuthDialog apiBaseUrl="http://api" initialMode="login" onClose={() => undefined} onAuthed={vi.fn()} />);
    expect(screen.getByRole("heading", { name: "Welcome back" })).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "a@b.co" } });
    fireEvent.change(screen.getByLabelText(/Password/), { target: { value: "nope" } });
    fireEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Wrong email or password");

    fireEvent.click(screen.getByRole("button", { name: "Create one" }));
    expect(screen.getByRole("heading", { name: "Create your account" })).toBeTruthy();
  });

  it("closes on Escape", () => {
    const onClose = vi.fn();
    render(<AuthDialog apiBaseUrl="http://api" onClose={onClose} onAuthed={vi.fn()} />);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });
});

describe("MemoryProfilePanel", () => {
  it("asks guests to log in and never calls the API", () => {
    const f = vi.spyOn(globalThis, "fetch");
    const onLogin = vi.fn();
    render(<MemoryProfilePanel apiBaseUrl="http://api" token={null} onLoginClick={onLogin} refreshKey={0} />);
    fireEvent.click(screen.getByRole("button", { name: /log in to keep a notebook/i }));
    expect(onLogin).toHaveBeenCalled();
    expect(f).not.toHaveBeenCalled();
  });
});

describe("InterviewHistory", () => {
  const summary = {
    session_id: "s1", role_title: "Backend Engineer", overall_score: 4.2,
    recommendation: "Hire — solid depth", turns_evaluated: 3, created_at: Date.now() / 1000,
  };
  const record = {
    ...summary, user_turns: [],
    scorecard: {
      role_title: "Backend Engineer", candidate_name: "Alex", turns_evaluated: 3,
      avg_technical_depth: 4, avg_clarity: 4, avg_role_alignment: 4, overall_score: 4.2,
      strengths: ["Redis"], weak_areas: ["Kafka"], recommendation: "Hire — solid depth", turn_evaluations: [],
    },
  };

  it("lists interviews, opens a debrief and deletes one", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockImplementation(async (url, init) => {
      if (init?.method === "DELETE") return json({ deleted: "s1" });
      if (String(url).endsWith("/api/interviews")) return json({ interviews: f.mock.calls.some(([, i]) => i?.method === "DELETE") ? [] : [summary] });
      return json(record);
    });
    render(<InterviewHistory apiBaseUrl="http://api" token="tok" refreshKey={0} />);

    fireEvent.click(await screen.findByRole("button", { name: /Backend Engineer/ }));
    expect(await screen.findByLabelText("Final interview report")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Delete interview/ }));
    expect(await screen.findByText("No finished interviews yet.")).toBeTruthy();
    expect(screen.queryByLabelText("Final interview report")).toBeNull();
  });

  it("renders nothing for guests", () => {
    const { container } = render(<InterviewHistory apiBaseUrl="http://api" token={null} refreshKey={0} />);
    expect(container.innerHTML).toBe("");
  });
});
