import { ReactNode, useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { Database, Download, ExternalLink, LogOut, SlidersHorizontal, Trash2, User } from "lucide-react";
import { AppShell } from "../components/Layout";
import { Modal } from "../components/ui/Modal";
import { useToast } from "../components/ui/Toast";
import { displayName, initialsOf } from "../lib/auth";
import { formatDate } from "../lib/format";
import { deleteAllMemory, exportMemoryNotebook, fetchInterviews, fetchMemoryNotebook } from "../lib/interviewApi";
import { loadPrefs, savePrefs } from "../lib/prefs";
import { useSession } from "../lib/session";

const SECTIONS = [
  { id: "profile", label: "Profile", icon: User },
  { id: "preferences", label: "Preferences", icon: SlidersHorizontal },
  { id: "data", label: "Notebook & data", icon: Database },
  { id: "account", label: "Account", icon: LogOut },
] as const;
type SectionId = (typeof SECTIONS)[number]["id"];

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function Section({ id, title, hint, children }: { id: string; title: string; hint: string; children: ReactNode }) {
  return (
    <section className="panel rise-fast" aria-labelledby={`${id}-h`}>
      <div className="panel-head">
        <h2 id={`${id}-h`} className="h-card" style={{ marginBottom: 4 }}>{title}</h2>
        <p className="hint">{hint}</p>
      </div>
      {children}
    </section>
  );
}

function Row({ title, hint, children, id }: { title: string; hint?: string; children: ReactNode; id?: string }) {
  return (
    <div className="panel-row">
      <div style={{ flex: "1 1 260px", minWidth: 0 }}>
        <div id={id} style={{ fontWeight: 600, fontSize: 15 }}>{title}</div>
        {hint && <div className="hint" style={{ marginTop: 4 }}>{hint}</div>}
      </div>
      <div style={{ flex: "none", display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>{children}</div>
    </div>
  );
}

function DeleteAll({ onClose, onDone }: { onClose: () => void; onDone: (n: number) => void }) {
  const { apiBaseUrl, token } = useSession();
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ok = typed.trim().toLowerCase() === "delete";
  return (
    <Modal
      title="Delete your whole notebook?"
      icon={<Trash2 size={20} aria-hidden="true" />}
      role="alertdialog"
      onClose={onClose}
      onSubmit={async (e) => {
        e.preventDefault();
        if (!ok) return;
        setBusy(true);
        try {
          onDone(await deleteAllMemory(apiBaseUrl, token as string));
        } catch (err) {
          setError(err instanceof Error ? err.message : "Could not delete your notebook.");
          setBusy(false);
        }
      }}
      actions={
        <>
          <button type="button" className="btn b-line" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn b-sig" disabled={!ok || busy}>{busy ? "Deleting…" : "Delete everything"}</button>
        </>
      }
    >
      <p>Every note and its audit trail will be removed. The interviewer starts from scratch next time. Saved interviews stay. This can't be undone.</p>
      <label className="label" htmlFor="confirm-delete" style={{ marginTop: 16 }}>Type <strong>delete</strong> to confirm</label>
      <input id="confirm-delete" className="field" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" data-autofocus />
      {error && <p role="alert" className="field-error">{error}</p>}
    </Modal>
  );
}

function SignedInSettings() {
  const { apiBaseUrl, token, user, provider, manageAccount, signOut } = useSession();
  const toast = useToast();
  const navigate = useNavigate();
  const { hash } = useLocation();
  const fromHash = SECTIONS.find((s) => `#${s.id}` === hash)?.id;
  const [sec, setSec] = useState<SectionId>(fromHash ?? "profile");
  const [prefs, setPrefs] = useState(loadPrefs);
  const [counts, setCounts] = useState<{ notes: number; audit: number; interviews: number } | null>(null);
  const [exporting, setExporting] = useState(false);
  const [confirm, setConfirm] = useState(false);

  useEffect(() => {
    if (fromHash) setSec(fromHash);
  }, [fromHash]);

  useEffect(() => {
    if (!token) return;
    Promise.all([fetchMemoryNotebook(apiBaseUrl, token), fetchInterviews(apiBaseUrl, token)])
      .then(([nb, list]) => setCounts({ notes: nb.memories.length, audit: nb.audit.length, interviews: list.length }))
      .catch(() => setCounts(null));
  }, [apiBaseUrl, token]);

  if (!user) return null;

  const exportNow = async () => {
    setExporting(true);
    try {
      const data = await exportMemoryNotebook(apiBaseUrl, token as string);
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `callback-notebook-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      toast("Notebook downloaded");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not export your notebook.", { tone: "bad" });
    } finally {
      setExporting(false);
    }
  };

  const pick = (id: SectionId) => {
    setSec(id);
    window.history.replaceState(null, "", `#${id}`);
  };

  return (
    <div className="settings">
      <nav aria-label="Settings sections" className="settings-nav">
        {SECTIONS.map(({ id, label, icon: Icon }) => (
          <button key={id} type="button" className="side-link" aria-current={sec === id ? "page" : undefined} onClick={() => pick(id)}>
            <Icon size={16} aria-hidden="true" />{label}
          </button>
        ))}
      </nav>

      <div className="settings-body" key={sec}>
        {sec === "profile" && (
          <Section id="profile" title="Profile" hint={provider === "clerk" ? "Your name and photo come from your Google account." : "The account you sign in with."}>
            <div className="panel-row">
              <span className="avatar xl">{initialsOf(user)}</span>
              <div style={{ flex: "1 1 220px", minWidth: 0 }}>
                <div style={{ font: "600 22px/1.2 var(--display)" }}>{displayName(user)}</div>
                <div className="hint" style={{ marginTop: 4, fontSize: 14, overflowWrap: "anywhere" }}>{user.email}</div>
                <div className="mono hint" style={{ marginTop: 8, fontSize: 12 }}>MEMBER SINCE {formatDate(user.created_at).toUpperCase()}</div>
              </div>
            </div>
            <div className="panel-foot">
              {provider === "clerk" && manageAccount ? (
                <button type="button" className="btn b-line btn-sm" onClick={manageAccount}>Manage account<ExternalLink size={14} aria-hidden="true" /></button>
              ) : (
                <span className="hint">Signed in with email and password.</span>
              )}
            </div>
          </Section>
        )}

        {sec === "preferences" && (
          <Section id="preferences" title="Interview preferences" hint="Applied to every new call. Saved on this device as you change them.">
            <Row id="captions-label" title="Show captions" hint="Show the interviewer's words on screen. You can still switch them off mid-call.">
              <button
                type="button"
                role="switch"
                className="switch"
                aria-checked={prefs.captions}
                aria-labelledby="captions-label"
                onClick={() => {
                  const next = { ...prefs, captions: !prefs.captions };
                  setPrefs(next);
                  savePrefs(next);
                  toast(next.captions ? "Captions on by default" : "Captions off by default");
                }}
              />
            </Row>
          </Section>
        )}

        {sec === "data" && (
          <Section id="data" title="Notebook & data" hint="Your notes, their audit trail and your interview history belong to you.">
            <Row title="What we keep" hint="Saved interviews, the notebook of things to work on, and why each note changed.">
              <span className="mono" style={{ fontSize: 13, color: "var(--ink-2)" }}>
                {counts ? [plural(counts.interviews, "interview"), plural(counts.notes, "note"), plural(counts.audit, "change")].join(" · ") : "–"}
              </span>
            </Row>
            <Row title="Export your notebook" hint="Every note and its audit trail as one JSON file.">
              <button type="button" className="btn b-line btn-sm" onClick={() => void exportNow()} disabled={exporting}>
                <Download size={15} aria-hidden="true" />{exporting ? "Preparing…" : "Download JSON"}
              </button>
            </Row>
            <Row title="Delete your notebook" hint="Removes every note and its history. Saved interviews stay.">
              <button type="button" className="btn b-danger btn-sm" onClick={() => setConfirm(true)} disabled={counts?.notes === 0}>Delete all notes</button>
            </Row>
          </Section>
        )}

        {sec === "account" && (
          <Section id="account" title="Account" hint="Sign out on this device. Your interviews and notebook stay saved.">
            <Row title="Sign out" hint={`Signed in as ${user.email}.`}>
              <button type="button" className="btn b-line btn-sm" onClick={async () => { await signOut(); navigate("/"); }}>
                <LogOut size={15} aria-hidden="true" />Sign out
              </button>
            </Row>
          </Section>
        )}
      </div>

      {confirm && (
        <DeleteAll
          onClose={() => setConfirm(false)}
          onDone={(n) => {
            setConfirm(false);
            setCounts((c) => (c ? { ...c, notes: 0, audit: 0 } : c));
            toast(`Deleted ${n} note${n === 1 ? "" : "s"}`);
          }}
        />
      )}
    </div>
  );
}

export function SettingsPage() {
  const { user, ready, openAuth } = useSession();
  return (
    <AppShell>
      <h1 className="settings-title">Settings</h1>
      {!ready ? (
        <div className="skel" style={{ height: 200 }} aria-busy="true" aria-label="Loading settings" />
      ) : user ? (
        <SignedInSettings />
      ) : (
        <div className="empty-dashed" style={{ padding: 40 }}>
          <div className="empty-title" style={{ color: "var(--ink)" }}>Sign in to manage your account.</div>
          <p className="hint" style={{ marginBottom: 16 }}>Guests have nothing stored, so there's nothing to manage.</p>
          <button type="button" className="btn b-ink btn-sm" onClick={() => openAuth("login")}>Sign in</button>
        </div>
      )}
    </AppShell>
  );
}
