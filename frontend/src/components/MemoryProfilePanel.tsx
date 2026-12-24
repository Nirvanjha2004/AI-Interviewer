import { useCallback, useEffect, useState } from "react";
import {
  deleteMemory,
  editMemory,
  fetchMemoryNotebook,
  formatMemoryScore,
  groupMemories,
  MemoryAuditEntry,
  MemoryItem,
  MemoryNotebook,
} from "../lib/interviewApi";

interface MemoryProfilePanelProps {
  apiBaseUrl: string;
  userId: string;
  /** Bump this (e.g. when a session finishes) to reload the notebook. */
  refreshKey: number;
}

const OP_CLASS: Record<string, string> = {
  ADD: "live",
  UPDATE: "fast",
  DELETE: "barge",
  IGNORE: "",
};

const CATEGORY_LABEL: Record<MemoryItem["category"], string> = {
  weak_area: "Weak area",
  communication_habit: "Delivery habit",
  verified_strength: "Strength",
};

function MemoryRow({
  item,
  onEdit,
  onDelete,
}: {
  item: MemoryItem;
  onEdit: (item: MemoryItem, summary: string) => void;
  onDelete: (item: MemoryItem) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(item.summary);

  return (
    <li className="memory-row">
      <div className="memory-row-top">
        <strong>{item.topic}</strong>
        <span className="badge">{CATEGORY_LABEL[item.category]}</span>
        <span className="badge">{formatMemoryScore(item.latest_score)}</span>
        <span className="badge">seen {item.times_observed}x</span>
      </div>
      {editing ? (
        <div className="memory-edit">
          <textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            rows={2}
            aria-label={`Edit note for ${item.topic}`}
          />
          <button
            type="button"
            className="btn-secondary"
            onClick={() => {
              onEdit(item, draft.trim());
              setEditing(false);
            }}
            disabled={!draft.trim()}
          >
            Save
          </button>
          <button type="button" className="btn-secondary" onClick={() => setEditing(false)}>
            Cancel
          </button>
        </div>
      ) : (
        <p>{item.summary}</p>
      )}
      {!editing && (
        <div className="memory-actions">
          <button type="button" className="btn-secondary" onClick={() => setEditing(true)}>
            Edit
          </button>
          <button type="button" className="btn-danger" onClick={() => onDelete(item)}>
            Delete
          </button>
        </div>
      )}
    </li>
  );
}

function AuditTrail({ entries }: { entries: MemoryAuditEntry[] }) {
  if (entries.length === 0) return <p className="memory-empty">No decisions yet.</p>;
  return (
    <ul className="memory-audit">
      {entries.map((a) => (
        <li key={a.id}>
          <span className={`badge ${OP_CLASS[a.op] ?? ""}`}>{a.op}</span>{" "}
          <span>{a.message}</span>{" "}
          <span className="memory-reason">({a.reason})</span>
        </li>
      ))}
    </ul>
  );
}

export function MemoryProfilePanel({
  apiBaseUrl,
  userId,
  refreshKey,
}: MemoryProfilePanelProps) {
  const [open, setOpen] = useState(false);
  const [notebook, setNotebook] = useState<MemoryNotebook>({ memories: [], audit: [] });
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      setNotebook(await fetchMemoryNotebook(apiBaseUrl, userId));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load notebook.");
    }
  }, [apiBaseUrl, userId]);

  useEffect(() => {
    void reload();
  }, [reload, refreshKey]);

  const { active, mastered } = groupMemories(notebook.memories);

  const run = async (action: () => Promise<void>) => {
    try {
      await action();
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    }
  };

  return (
    <section className="memory-card" aria-label="Your coaching notebook">
      <div className="scorer-header">
        <div>
          <h3>My Weak Areas & Progress (Coaching Notebook)</h3>
          <p>
            What the interviewer remembers about you across sessions. Edit or delete
            anything you disagree with.
          </p>
        </div>
        <button type="button" className="btn-secondary" onClick={() => setOpen((v) => !v)}>
          {open ? "Hide Notebook" : `Show Notebook (${active.length} active)`}
        </button>
      </div>

      {error && <p className="memory-error">{error}</p>}

      {open && (
        <div className="memory-body">
          <h4>Active ({active.length})</h4>
          {active.length === 0 ? (
            <p className="memory-empty">
              Nothing tracked yet. Finish an interview and your notebook fills in.
            </p>
          ) : (
            <ul className="memory-list">
              {active.map((m) => (
                <MemoryRow
                  key={m.id}
                  item={m}
                  onEdit={(item, summary) =>
                    run(() => editMemory(apiBaseUrl, item.id, { summary }, userId))
                  }
                  onDelete={(item) => run(() => deleteMemory(apiBaseUrl, item.id, userId))}
                />
              ))}
            </ul>
          )}

          <h4>Mastered ({mastered.length})</h4>
          {mastered.length > 0 && (
            <ul className="memory-list">
              {mastered.map((m) => (
                <MemoryRow
                  key={m.id}
                  item={m}
                  onEdit={(item, summary) =>
                    run(() => editMemory(apiBaseUrl, item.id, { summary }, userId))
                  }
                  onDelete={(item) => run(() => deleteMemory(apiBaseUrl, item.id, userId))}
                />
              ))}
            </ul>
          )}

          <h4>Why it changed (audit trail)</h4>
          <AuditTrail entries={notebook.audit} />
        </div>
      )}
    </section>
  );
}
