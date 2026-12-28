// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FinalScorecard, InterviewSummary, MemoryItem } from "../../lib/interviewApi";
import { AuthDialog } from "../AuthDialog";
import { HistoryTable } from "../dashboard/HistoryTable";
import { NotebookBoard } from "../dashboard/NotebookBoard";
import { Debrief } from "../Debrief";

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

const summary = (id: string, role: string, score: number, rec: string): InterviewSummary => ({
  session_id: id, role_title: role, overall_score: score, recommendation: rec, turns_evaluated: 3, created_at: Date.now() / 1000,
});

describe("HistoryTable", () => {
  const items = [
    summary("s1", "Backend Engineer", 4.2, "Strong Hire — solid depth"),
    summary("s2", "Data Engineer", 2.4, "Needs More Practice — vague"),
  ];
  const renderTable = (list = items, onDelete = vi.fn()) =>
    render(<MemoryRouter><HistoryTable items={list} onDelete={onDelete} /></MemoryRouter>);

  it("searches, filters by verdict and clears", () => {
    renderTable();
    expect(screen.getAllByRole("row")).toHaveLength(3);
    fireEvent.change(screen.getByLabelText("Search interviews"), { target: { value: "data" } });
    expect(screen.queryByText("Backend Engineer")).toBeNull();
    expect(screen.getByText("Data Engineer")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Search interviews"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Hire" }));
    expect(screen.queryByText("Data Engineer")).toBeNull();

    fireEvent.change(screen.getByLabelText("Search interviews"), { target: { value: "zzz" } });
    expect(screen.getByText("No interviews match.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(screen.getByText("Data Engineer")).toBeTruthy();
  });

  it("sorts by score", () => {
    renderTable([items[1], items[0]]);
    fireEvent.click(screen.getByRole("button", { name: /Score/ }));
    const firstRow = screen.getAllByRole("row")[1];
    expect(within(firstRow).getByText("Backend Engineer")).toBeTruthy();
  });

  it("asks to delete from the row menu", () => {
    const onDelete = vi.fn();
    renderTable(items, onDelete);
    fireEvent.click(screen.getAllByRole("button", { name: /Actions for Backend Engineer/ })[0]);
    fireEvent.click(screen.getByRole("menuitem", { name: "Delete interview" }));
    expect(onDelete).toHaveBeenCalledWith(items[0]);
  });

  it("shows a first-run empty state", () => {
    renderTable([]);
    expect(screen.getByText("No finished interviews yet.")).toBeTruthy();
  });
});

const note = (id: string, topic: string, status: MemoryItem["status"]): MemoryItem => ({
  id, category: "weak_area", topic, summary: `${topic} summary`, latest_score: 2, times_observed: 2,
  status, created_at: 0, updated_at: 0, user_id: "u", source_session_id: null,
} as unknown as MemoryItem);

describe("NotebookBoard", () => {
  it("puts notes in the right column and opens one", () => {
    const onOpen = vi.fn();
    const memories = [note("m1", "Quantify outcomes", "active"), note("m2", "Rambling openings", "resolved")];
    render(<NotebookBoard memories={memories} onMove={vi.fn()} onOpen={onOpen} />);
    const working = screen.getByRole("region", { name: "Working on" });
    const mastered = screen.getByRole("region", { name: "Mastered" });
    expect(within(working).getByText("Quantify outcomes")).toBeTruthy();
    expect(within(mastered).getByText("Rambling openings")).toBeTruthy();
    fireEvent.click(within(working).getByText("Quantify outcomes"));
    expect(onOpen).toHaveBeenCalledWith(memories[0]);
  });

  it("shows a drop hint in an empty column", () => {
    render(<NotebookBoard memories={[note("m1", "Quantify outcomes", "active")]} onMove={vi.fn()} onOpen={vi.fn()} />);
    expect(screen.getByText(/Drag a note here once you've nailed it/)).toBeTruthy();
  });
});

describe("Debrief", () => {
  const scorecard: FinalScorecard = {
    role_title: "Backend Engineer", candidate_name: "Alex", turns_evaluated: 1,
    avg_technical_depth: 4, avg_clarity: 3, avg_role_alignment: 4, overall_score: 3.7,
    strengths: ["Concrete retry design"], weak_areas: ["Breaker thresholds"],
    recommendation: "Lean Hire — clear system design",
    turn_evaluations: [{
      turn_id: 1, stage: "core_questions", topic: "Retries", technical_depth: 4, clarity: 3, role_alignment: 4,
      detected_weak_area: "Thresholds stayed vague", needs_probe: true, whisper_to_interviewer: "Ask what tripped it",
      prompt_injection_detected: false,
    }],
  } as FinalScorecard;

  it("shows the verdict and switches tabs", () => {
    render(<Debrief scorecard={scorecard} meta="DEC 28" userTurns={["My answer"]} />);
    expect(screen.getByLabelText("Final interview report")).toBeTruthy();
    expect(screen.getByText("Lean Hire")).toBeTruthy();
    expect(screen.getByText("Concrete retry design")).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: "Answer by answer" }));
    // The flagged answer starts open.
    expect(screen.getByText("Ask what tripped it")).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: "Transcript" }));
    expect(screen.getByText("My answer")).toBeTruthy();
  });
});
