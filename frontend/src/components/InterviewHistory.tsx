import { useCallback, useEffect, useState } from "react";
import {
  deleteInterview,
  fetchInterview,
  fetchInterviews,
  InterviewRecord,
  InterviewSummary,
} from "../lib/interviewApi";
import { ReportCard, verdictOf } from "./LiveScoreDrawer";

interface InterviewHistoryProps {
  apiBaseUrl: string;
  token: string | null;
  /** Bump when an interview finishes so the list reloads. */
  refreshKey: number;
}

export function formatWhen(epochSeconds: number, now: number = Date.now()): string {
  const diffMin = Math.round((now - epochSeconds * 1000) / 60000);
  if (diffMin < 1) return "just now";
  if (diffMin < 60) return `${diffMin} min ago`;
  if (diffMin < 60 * 24) return `${Math.round(diffMin / 60)} h ago`;
  return new Date(epochSeconds * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export function InterviewHistory({ apiBaseUrl, token, refreshKey }: InterviewHistoryProps) {
  const [items, setItems] = useState<InterviewSummary[]>([]);
  const [open, setOpen] = useState<InterviewRecord | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    if (!token) return setItems([]);
    try {
      setItems(await fetchInterviews(apiBaseUrl, token));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load your interviews.");
    }
  }, [apiBaseUrl, token]);

  useEffect(() => {
    void reload();
  }, [reload, refreshKey]);

  if (!token) return null;

  const show = async (id: string) => {
    try {
      setOpen(await fetchInterview(apiBaseUrl, id, token));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open that interview.");
    }
  };

  const remove = async (id: string) => {
    try {
      await deleteInterview(apiBaseUrl, id, token);
      if (open?.session_id === id) setOpen(null);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete that interview.");
    }
  };

  return (
    <section className="card history-card" aria-label="My interviews">
      <div className="scorer-header">
        <div>
          <h3>My interviews</h3>
          <p>Every finished interview, newest first. Open one to see its debrief again.</p>
        </div>
      </div>
      {error && <p className="memory-error">{error}</p>}
      {items.length === 0 ? (
        <p className="memory-empty">No finished interviews yet.</p>
      ) : (
        <ul className="history-list">
          {items.map((it) => (
            <li key={it.session_id} className={open?.session_id === it.session_id ? "on" : ""}>
              <button type="button" className="history-open" onClick={() => void show(it.session_id)}>
                <strong>{it.overall_score.toFixed(1)}</strong>
                <span>
                  {it.role_title}
                  <small>
                    {verdictOf(it.recommendation)} · {it.turns_evaluated} answers · {formatWhen(it.created_at)}
                  </small>
                </span>
              </button>
              <button
                type="button"
                className="btn-ghost danger"
                aria-label={`Delete interview from ${formatWhen(it.created_at)}`}
                onClick={() => void remove(it.session_id)}
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
      {open && (
        <div className="history-detail">
          <button type="button" className="btn-ghost" onClick={() => setOpen(null)}>
            Close debrief
          </button>
          <ReportCard scorecard={open.scorecard} />
        </div>
      )}
    </section>
  );
}
