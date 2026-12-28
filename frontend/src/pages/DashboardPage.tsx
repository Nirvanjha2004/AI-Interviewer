import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { AlertCircle, RotateCcw } from "lucide-react";
import { HistoryTable } from "../components/dashboard/HistoryTable";
import { CATEGORY_LABEL, NotebookBoard } from "../components/dashboard/NotebookBoard";
import { AppShell } from "../components/Layout";
import { ConfirmDialog, Drawer } from "../components/ui/Modal";
import { useToast } from "../components/ui/Toast";
import { firstName } from "../lib/auth";
import { formatDate, formatWhen, greeting } from "../lib/format";
import { useProgress } from "../lib/hooks";
import {
  deleteInterview, deleteMemory, editMemory, fetchInterviews, fetchMemoryNotebook, formatMemoryScore,
  InterviewSummary, MemoryItem, MemoryNotebook, setMemoryStatus,
} from "../lib/interviewApi";
import { useSession } from "../lib/session";

function Trend({ items }: { items: InterviewSummary[] }) {
  const last = [...items].sort((a, b) => a.created_at - b.created_at).slice(-8);
  if (last.length < 2) {
    return <p className="hint" style={{ padding: "28px 0" }}>Your score trend appears after two finished interviews.</p>;
  }
  const x = (i: number) => 10 + (i * 580) / (last.length - 1);
  const y = (s: number) => 110 - (Math.max(0, Math.min(5, s)) / 5) * 100;
  const pts = last.map((it, i) => `${x(i).toFixed(1)},${y(it.overall_score).toFixed(1)}`).join(" ");
  const first = last[0].overall_score;
  const end = last[last.length - 1].overall_score;
  return (
    <svg viewBox="0 0 600 120" preserveAspectRatio="none" role="img" aria-label={`Scores went from ${first.toFixed(1)} to ${end.toFixed(1)} over your last ${last.length} interviews`} className="trend">
      {[20, 60, 100].map((v) => <line key={v} x1="0" y1={v} x2="600" y2={v} stroke="var(--line-2)" />)}
      <polyline className="draw-line" points={pts} fill="none" stroke="var(--ink)" strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      <circle cx={x(last.length - 1)} cy={y(end)} r="5" fill="var(--signal)" />
    </svg>
  );
}

function Stats({ interviews, memories }: { interviews: InterviewSummary[]; memories: MemoryItem[] }) {
  const k = useProgress(true, 1000);
  const byDate = [...interviews].sort((a, b) => a.created_at - b.created_at);
  const latest = byDate[byDate.length - 1];
  const firstScore = byDate[0]?.overall_score ?? 0;
  const delta = latest ? latest.overall_score - firstScore : 0;
  const avg = interviews.length ? interviews.reduce((a, i) => a + i.overall_score, 0) / interviews.length : 0;
  const weekAgo = Date.now() / 1000 - 7 * 86400;
  const thisWeek = interviews.filter((i) => i.created_at > weekAgo).length;
  // Strengths are kept too, but they aren't things to work on.
  const active = memories.filter((m) => m.status === "active" && m.category !== "verified_strength").length;
  const cells = [
    { label: "Interviews", shown: String(Math.round(interviews.length * k)), delta: thisWeek ? `+${thisWeek} this week` : "", sub: byDate[0] ? `Since ${formatDate(byDate[0].created_at)}` : "None yet" },
    { label: "Latest score", shown: latest ? (latest.overall_score * k).toFixed(1) : "–", delta: byDate.length > 1 && delta !== 0 ? `${delta > 0 ? "+" : "−"}${Math.abs(delta).toFixed(1)}` : "", deltaBad: delta < 0, sub: byDate.length > 1 ? `${delta >= 0 ? "Up" : "Down"} from ${firstScore.toFixed(1)} in your first` : "Out of 5" },
    { label: "Average score", shown: interviews.length ? (avg * k).toFixed(1) : "–", delta: "", sub: "Across all interviews" },
    { label: "Active notes", shown: String(Math.round(active * k)), delta: "", sub: "Things to work on next time" },
  ];
  return (
    <section aria-label="Summary" className="stats">
      {cells.map((c) => (
        <div key={c.label} className="stat">
          <div className="kicker" style={{ marginBottom: 14 }}>{c.label}</div>
          <div style={{ display: "flex", alignItems: "baseline", gap: 10 }}>
            <span className="stat-num">{c.shown}</span>
            {c.delta && <span className={`stat-delta ${c.deltaBad ? "bad" : ""}`}>{c.delta}</span>}
          </div>
          <div className="hint" style={{ marginTop: 8 }}>{c.sub}</div>
        </div>
      ))}
      <div className="stat stat-wide">
        <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 12, flexWrap: "wrap", gap: 8 }}>
          <span className="kicker">Overall score, recent interviews</span><span className="hint">Out of 5</span>
        </div>
        <Trend items={interviews} />
      </div>
    </section>
  );
}

function DashboardSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading your dashboard">
      <div className="stats" style={{ marginBottom: 40 }}>
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="stat"><div className="skel" style={{ height: 12, width: 90, marginBottom: 18 }} /><div className="skel" style={{ height: 36, width: 70 }} /></div>
        ))}
      </div>
      <div className="skel" style={{ height: 24, width: 180, marginBottom: 16 }} />
      {[0, 1, 2].map((i) => <div key={i} className="skel" style={{ height: 56, marginBottom: 8 }} />)}
    </div>
  );
}

function NoteDrawer({ note, notebook, onClose, onSave, onDelete, onMove }: {
  note: MemoryItem;
  notebook: MemoryNotebook;
  onClose: () => void;
  onSave: (summary: string) => Promise<void>;
  onDelete: () => void;
  onMove: () => void;
}) {
  const [draft, setDraft] = useState(note.summary);
  const [busy, setBusy] = useState(false);
  const audit = notebook.audit.filter((a) => a.memory_id === note.id).slice(0, 8);
  return (
    <Drawer title={note.topic} eyebrow={`${CATEGORY_LABEL[note.category]} · ${note.status === "resolved" ? "Mastered" : "Working on"}`} onClose={onClose}>
      <div style={{ display: "flex", gap: 24 }}>
        <div><div className="mono" style={{ fontSize: 24 }}>{formatMemoryScore(note.latest_score)}</div><div className="hint">latest score</div></div>
        <div><div className="mono" style={{ fontSize: 24 }}>{note.times_observed}×</div><div className="hint">times observed</div></div>
      </div>
      <div>
        <label className="label" htmlFor="note-edit">What to remember</label>
        <textarea id="note-edit" className="field" rows={4} maxLength={500} value={draft} onChange={(e) => setDraft(e.target.value)} />
        <div style={{ display: "flex", gap: 8, marginTop: 10, flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn b-ink btn-sm"
            disabled={!draft.trim() || draft.trim() === note.summary || busy}
            onClick={async () => {
              setBusy(true);
              await onSave(draft.trim());
              setBusy(false);
            }}
          >
            {busy ? "Saving…" : "Save note"}
          </button>
          <button type="button" className="btn b-line btn-sm" onClick={onMove}>
            {note.status === "resolved" ? "Put back on my list" : "Mark as mastered"}
          </button>
        </div>
      </div>
      <div>
        <div className="kicker" style={{ marginBottom: 12 }}>Why it changed</div>
        {audit.length === 0 ? (
          <p className="hint">No decisions recorded for this note yet.</p>
        ) : (
          <ol className="timeline">
            {audit.map((a) => (
              <li key={a.id}><span className="mono hint" style={{ fontSize: 11 }}>{formatWhen(a.created_at)} · {a.op}</span><br />{a.message}{a.reason && <span className="hint"> ({a.reason})</span>}</li>
            ))}
          </ol>
        )}
      </div>
      <div style={{ paddingTop: 20, borderTop: "1px solid var(--line-2)" }}>
        <button type="button" className="btn b-danger btn-sm" onClick={onDelete}>Delete this note</button>
      </div>
    </Drawer>
  );
}

type Load = { status: "loading" } | { status: "error"; message: string } | { status: "ready" };

function SignedInDashboard() {
  const { apiBaseUrl, token, user } = useSession();
  const toast = useToast();
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const [interviews, setInterviews] = useState<InterviewSummary[]>([]);
  const [notebook, setNotebook] = useState<MemoryNotebook>({ memories: [], audit: [] });
  const [toDelete, setToDelete] = useState<InterviewSummary | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const [noteToDelete, setNoteToDelete] = useState<MemoryItem | null>(null);

  const reload = useCallback(async () => {
    if (!token) return;
    try {
      const [list, nb] = await Promise.all([fetchInterviews(apiBaseUrl, token), fetchMemoryNotebook(apiBaseUrl, token)]);
      setInterviews(list);
      setNotebook(nb);
      setLoad({ status: "ready" });
    } catch (err) {
      setLoad({ status: "error", message: err instanceof Error ? err.message : "Could not load your dashboard." });
    }
  }, [apiBaseUrl, token]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const move = async (m: MemoryItem, status: MemoryItem["status"]) => {
    // Optimistic: the card lands at once, and goes back if the server says no.
    setNotebook((nb) => ({ ...nb, memories: nb.memories.map((x) => (x.id === m.id ? { ...x, status } : x)) }));
    try {
      await setMemoryStatus(apiBaseUrl, m.id, status, token as string);
      toast(status === "resolved" ? `"${m.topic}" moved to mastered` : `"${m.topic}" is back on your list`);
      void reload();
    } catch (err) {
      setNotebook((nb) => ({ ...nb, memories: nb.memories.map((x) => (x.id === m.id ? { ...x, status: m.status } : x)) }));
      toast(err instanceof Error ? err.message : "Could not move that note.", { tone: "bad" });
    }
  };

  const open = notebook.memories.find((m) => m.id === openId) ?? null;

  if (load.status === "loading") return <DashboardSkeleton />;
  if (load.status === "error") {
    return (
      <div className="empty-page">
        <div className="alert bad" role="alert" style={{ marginBottom: 16 }}><AlertCircle size={18} aria-hidden="true" /><span>{load.message}</span></div>
        <button type="button" className="btn b-line" onClick={() => { setLoad({ status: "loading" }); void reload(); }}><RotateCcw size={15} aria-hidden="true" />Try again</button>
      </div>
    );
  }

  return (
    <>
      <div className="page-head" style={{ marginBottom: 36 }}>
        <div>
          <p className="kicker" style={{ marginBottom: 14 }}>{new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}</p>
          <h1 className="display-1">{greeting()}, {user ? firstName(user) : "there"}.</h1>
        </div>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <Link className="btn b-line" to="/interview">Freeform call</Link>
          <Link className="btn b-ink" to="/prepare">New interview</Link>
        </div>
      </div>

      <Stats interviews={interviews} memories={notebook.memories} />

      <section aria-labelledby="history-h" style={{ marginBottom: 56 }}>
        <HistoryTable items={interviews} onDelete={setToDelete} />
      </section>

      <section id="notebook" aria-labelledby="notebook-h">
        <div className="toolbar" style={{ marginBottom: 8 }}>
          <h2 id="notebook-h" className="h-section" style={{ marginRight: "auto" }}>Coaching notebook</h2>
          <Link className="nl" to="/settings#data" style={{ fontSize: 13 }}>Export or delete</Link>
        </div>
        <p className="hint" style={{ margin: "0 0 20px", maxWidth: 620, fontSize: 14 }}>
          What the interviewer will remember next time. Drag a note to Mastered when you've nailed it, or back if it slips. Open one to edit it.
        </p>
        {notebook.memories.length === 0 ? (
          <div className="empty-dashed" style={{ padding: 40, fontSize: 14 }}>Nothing tracked yet. Finish an interview and your notebook fills in.</div>
        ) : (
          <NotebookBoard memories={notebook.memories} onMove={(m, s) => void move(m, s)} onOpen={(m) => setOpenId(m.id)} />
        )}
      </section>

      {open && (
        <NoteDrawer
          key={open.id}
          note={open}
          notebook={notebook}
          onClose={() => setOpenId(null)}
          onMove={() => void move(open, open.status === "resolved" ? "active" : "resolved")}
          onSave={async (summary) => {
            try {
              await editMemory(apiBaseUrl, open.id, { summary }, token as string);
              toast("Note saved");
              await reload();
            } catch (err) {
              toast(err instanceof Error ? err.message : "Could not save that note.", { tone: "bad" });
            }
          }}
          onDelete={() => setNoteToDelete(open)}
        />
      )}

      {noteToDelete && (
        <ConfirmDialog
          title="Delete this note?"
          body={`"${noteToDelete.topic}" will be removed from your notebook. The interviewer stops probing it.`}
          confirmLabel="Delete note"
          onCancel={() => setNoteToDelete(null)}
          onConfirm={async () => {
            const n = noteToDelete;
            setNoteToDelete(null);
            setOpenId(null);
            try {
              await deleteMemory(apiBaseUrl, n.id, token as string);
              toast("Note deleted");
              await reload();
            } catch (err) {
              toast(err instanceof Error ? err.message : "Could not delete that note.", { tone: "bad" });
            }
          }}
        />
      )}

      {toDelete && (
        <ConfirmDialog
          title="Delete this interview?"
          body={`"${toDelete.role_title}" from ${formatDate(toDelete.created_at)} and its debrief will be removed. Your notebook keeps what it learned.`}
          confirmLabel="Delete"
          busy={deleting}
          onCancel={() => setToDelete(null)}
          onConfirm={async () => {
            setDeleting(true);
            try {
              await deleteInterview(apiBaseUrl, toDelete.session_id, token as string);
              setInterviews((list) => list.filter((i) => i.session_id !== toDelete.session_id));
              toast("Interview deleted");
            } catch (err) {
              toast(err instanceof Error ? err.message : "Could not delete that interview.", { tone: "bad" });
            } finally {
              setDeleting(false);
              setToDelete(null);
            }
          }}
        />
      )}
    </>
  );
}

export function DashboardPage() {
  const { user, ready, openAuth } = useSession();
  return (
    <AppShell>
      {!ready ? (
        <DashboardSkeleton />
      ) : !user ? (
        <div className="empty-page rise">
          <p className="kicker">Dashboard</p>
          <h1 className="display-1">Your progress lives here.</h1>
          <p className="empty-page-text">Sign in to see your past interviews and the coaching notebook that remembers what to drill next.</p>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <button type="button" className="btn b-ink" onClick={() => openAuth("login")}>Sign in</button>
            <button type="button" className="btn b-line" onClick={() => openAuth("signup")}>Create an account</button>
          </div>
        </div>
      ) : (
        <SignedInDashboard />
      )}
    </AppShell>
  );
}
