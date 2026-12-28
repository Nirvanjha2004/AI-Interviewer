import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { Copy, Trash2 } from "lucide-react";
import { Debrief } from "../components/Debrief";
import { AppShell } from "../components/Layout";
import { ConfirmDialog } from "../components/ui/Modal";
import { useToast } from "../components/ui/Toast";
import { formatDate, verdictOf } from "../lib/format";
import { deleteInterview, fetchInterview, InterviewRecord } from "../lib/interviewApi";
import { useSession } from "../lib/session";

type Load = { status: "loading" } | { status: "error"; message: string } | { status: "ready"; record: InterviewRecord };

/** A saved interview's debrief, from the dashboard. */
export function ReportPage() {
  const { sessionId = "" } = useParams();
  const { apiBaseUrl, token, user, ready, openAuth } = useSession();
  const navigate = useNavigate();
  const toast = useToast();
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!ready || !token) return;
    let alive = true;
    setLoad({ status: "loading" });
    fetchInterview(apiBaseUrl, sessionId, token)
      .then((record) => alive && setLoad({ status: "ready", record }))
      .catch((err: unknown) => alive && setLoad({ status: "error", message: err instanceof Error ? err.message : "Could not open that interview." }));
    return () => {
      alive = false;
    };
  }, [apiBaseUrl, sessionId, token, ready]);

  const crumbs = (
    <nav aria-label="Breadcrumb" className="breadcrumb">
      <Link to="/dashboard">Dashboard</Link><span aria-hidden="true">/</span><span aria-current="page">Debrief</span>
    </nav>
  );

  if (ready && !user) {
    return (
      <AppShell>
        <div className="empty-page rise">
          <p className="kicker">Debrief</p>
          <h1 className="display-1">Sign in to see this debrief.</h1>
          <p className="empty-page-text">Saved interviews belong to the account that took them.</p>
          <button type="button" className="btn b-ink" onClick={() => openAuth("login")}>Sign in</button>
        </div>
      </AppShell>
    );
  }

  if (!ready || load.status === "loading") {
    return (
      <AppShell>
        {crumbs}
        <div aria-busy="true" aria-label="Loading the debrief" style={{ display: "flex", gap: 40, flexWrap: "wrap", alignItems: "center" }}>
          <div className="skel" style={{ width: 184, height: 184, borderRadius: "50%" }} />
          <div style={{ flex: 1, minWidth: 260, display: "flex", flexDirection: "column", gap: 12 }}>
            <div className="skel" style={{ height: 16, width: 160 }} />
            <div className="skel" style={{ height: 40, width: "60%" }} />
            <div className="skel" style={{ height: 16, width: "80%" }} />
          </div>
        </div>
      </AppShell>
    );
  }

  if (load.status === "error") {
    return (
      <AppShell>
        {crumbs}
        <div className="empty-page rise">
          <p className="kicker sig">Not found</p>
          <h1 className="display-1">This debrief isn't here.</h1>
          <p role="alert" className="empty-page-text">{load.message} It may have been deleted.</p>
          <Link className="btn b-ink" to="/dashboard">Back to dashboard</Link>
        </div>
      </AppShell>
    );
  }

  const { record } = load;
  const sc = record.scorecard;
  const copy = async () => {
    const text = [
      `${sc.role_title || record.role_title} · ${formatDate(record.created_at)}`,
      `Overall ${sc.overall_score.toFixed(1)}/5 · ${verdictOf(sc.recommendation)}`,
      `Depth ${sc.avg_technical_depth.toFixed(1)} · Clarity ${sc.avg_clarity.toFixed(1)} · Role fit ${sc.avg_role_alignment.toFixed(1)}`,
      "",
      "What landed:",
      ...sc.strengths.map((s) => `- ${s}`),
      "",
      "Work on next:",
      ...sc.weak_areas.slice(0, 3).map((s) => `- ${s}`),
    ].join("\n");
    try {
      await navigator.clipboard.writeText(text);
      toast("Summary copied");
    } catch {
      toast("Your browser blocked copying.", { tone: "bad" });
    }
  };

  return (
    <AppShell>
      {crumbs}
      <Debrief
        scorecard={sc.role_title ? sc : { ...sc, role_title: record.role_title }}
        meta={`${formatDate(record.created_at).toUpperCase()} · ${record.turns_evaluated} ANSWERS`}
        userTurns={record.user_turns}
        actions={
          <>
            <Link className="btn b-ink" to="/prepare">Practise this role again</Link>
            <button type="button" className="btn b-line" onClick={() => void copy()}><Copy size={15} aria-hidden="true" />Copy summary</button>
            <button type="button" className="btn b-ghost" onClick={() => setConfirm(true)}><Trash2 size={15} aria-hidden="true" />Delete</button>
          </>
        }
      />
      {confirm && (
        <ConfirmDialog
          title="Delete this interview?"
          body="Its score and debrief will be removed. Your notebook keeps what it learned."
          confirmLabel="Delete"
          busy={busy}
          onCancel={() => setConfirm(false)}
          onConfirm={async () => {
            setBusy(true);
            try {
              await deleteInterview(apiBaseUrl, record.session_id, token as string);
              toast("Interview deleted");
              navigate("/dashboard", { replace: true });
            } catch (err) {
              toast(err instanceof Error ? err.message : "Could not delete that interview.", { tone: "bad" });
              setBusy(false);
              setConfirm(false);
            }
          }}
        />
      )}
    </AppShell>
  );
}
