import { FormEvent, useEffect, useRef, useState } from "react";
import { AuthSession, login, signup } from "../lib/auth";
import { CallbackMark } from "./CallbackMark";

interface AuthDialogProps {
  apiBaseUrl: string;
  initialMode?: "login" | "signup";
  onClose: () => void;
  onAuthed: (session: AuthSession) => void;
}

export function AuthDialog({ apiBaseUrl, initialMode = "signup", onClose, onAuthed }: AuthDialogProps) {
  const [mode, setMode] = useState<"login" | "signup">(initialMode);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const emailRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    emailRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const session = await (mode === "signup" ? signup : login)(apiBaseUrl, email, password);
      onAuthed(session);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="auth-title">
        <button type="button" className="modal-close" onClick={onClose} aria-label="Close">
          ×
        </button>
        <CallbackMark size={44} />
        <h2 id="auth-title">{mode === "signup" ? "Create your account" : "Welcome back"}</h2>
        <p className="muted-note">
          {mode === "signup"
            ? "An account keeps your coaching notebook, so every interview builds on the last one."
            : "Log in to pick up where your notebook left off."}
        </p>
        <form onSubmit={submit} className="auth-form">
          <label>
            Email
            <input
              ref={emailRef}
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </label>
          <label>
            Password
            <input
              type="password"
              autoComplete={mode === "signup" ? "new-password" : "current-password"}
              minLength={mode === "signup" ? 8 : undefined}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
            {mode === "signup" && <small>At least 8 characters.</small>}
          </label>
          {error && <p className="error-text" role="alert">{error}</p>}
          <button type="submit" className="btn-ink" disabled={busy}>
            {busy ? "Please wait…" : mode === "signup" ? "Create account" : "Log in"}
          </button>
        </form>
        <p className="auth-switch">
          {mode === "signup" ? "Already have an account?" : "New to Callback?"}{" "}
          <button type="button" className="link-btn" onClick={() => { setMode(mode === "signup" ? "login" : "signup"); setError(null); }}>
            {mode === "signup" ? "Log in" : "Create one"}
          </button>
        </p>
      </div>
    </div>
  );
}
