import { FormEvent, useState } from "react";
import { AlertCircle } from "lucide-react";
import { AuthSession, login, signup } from "../lib/auth";

export type PasswordMode = "login" | "signup";

interface Props {
  apiBaseUrl: string;
  mode: PasswordMode;
  onModeChange: (mode: PasswordMode) => void;
  onAuthed: (session: AuthSession) => void;
}

/** Email + password login, used when no Clerk key is set. */
export function PasswordAuthForm({ apiBaseUrl, mode, onModeChange, onAuthed }: Props) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onAuthed(await (mode === "signup" ? signup : login)(apiBaseUrl, email, password));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="auth-form">
      <div>
        <label className="label" htmlFor="auth-email">Email</label>
        <input id="auth-email" className="field" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required data-autofocus />
      </div>
      <div>
        <label className="label" htmlFor="auth-password">Password</label>
        <input
          id="auth-password"
          className="field"
          type="password"
          autoComplete={mode === "signup" ? "new-password" : "current-password"}
          minLength={mode === "signup" ? 8 : undefined}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          aria-describedby={mode === "signup" ? "auth-password-hint" : undefined}
        />
        {mode === "signup" && <p id="auth-password-hint" className="hint" style={{ marginTop: 8 }}>At least 8 characters.</p>}
      </div>
      {error && (
        <div className="alert bad rise-fast" role="alert">
          <AlertCircle size={18} aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}
      <button type="submit" className="btn b-ink btn-block btn-lg" disabled={busy}>
        {busy ? "Please wait…" : mode === "signup" ? "Create account" : "Log in"}
      </button>
      <p className="hint" style={{ textAlign: "center", fontSize: 14 }}>
        {mode === "signup" ? "Already have an account?" : "New to Callback?"}{" "}
        <button
          type="button"
          className="link-btn"
          onClick={() => {
            onModeChange(mode === "signup" ? "login" : "signup");
            setError(null);
          }}
        >
          {mode === "signup" ? "Log in" : "Create one"}
        </button>
      </p>
    </form>
  );
}
