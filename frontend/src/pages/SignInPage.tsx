import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { Check } from "lucide-react";
import { PasswordAuthForm, PasswordMode } from "../components/PasswordAuthForm";
import { Logo } from "../components/ui/Logo";
import { useSession } from "../lib/session";

function GoogleIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#4285F4" d="M45.1 24.5c0-1.6-.1-3.1-.4-4.5H24v8.5h11.8c-.5 2.8-2.1 5.1-4.4 6.7v5.5h7.1c4.2-3.8 6.6-9.5 6.6-16.2z" />
      <path fill="#34A853" d="M24 46c5.9 0 10.9-2 14.5-5.3l-7.1-5.5c-2 1.3-4.5 2.1-7.4 2.1-5.7 0-10.6-3.8-12.3-9H4.4v5.7C8 41.1 15.4 46 24 46z" />
      <path fill="#FBBC05" d="M11.7 28.3c-.4-1.3-.7-2.8-.7-4.3s.3-3 .7-4.3V14H4.4C2.9 17 2 20.4 2 24s.9 7 2.4 10z" />
      <path fill="#EA4335" d="M24 10.7c3.2 0 6.1 1.1 8.4 3.3l6.3-6.3C34.9 4.2 29.9 2 24 2 15.4 2 8 6.9 4.4 14l7.3 5.7c1.7-5.2 6.6-9 12.3-9z" />
    </svg>
  );
}

const PERKS = [
  "Every finished interview saved with its debrief",
  "A coaching notebook you can edit, export or wipe",
  "Questions personalised from your past gaps",
];

export function SignInPage() {
  const { apiBaseUrl, provider, user, ready, openAuth, acceptSession } = useSession();
  const navigate = useNavigate();
  const [mode, setMode] = useState<PasswordMode>("login");

  // Signed in (here, or in Clerk's window): go to the dashboard.
  useEffect(() => {
    if (ready && user) navigate("/dashboard", { replace: true });
  }, [ready, user, navigate]);

  return (
    <div className="signin">
      <aside className="signin-side">
        <Logo tone="light" />
        <div style={{ marginTop: "auto", maxWidth: 460 }}>
          <div className="live-tag" style={{ marginBottom: 20 }}><span className="dot tally" style={{ background: "var(--signal-bright)" }} />WHY SIGN IN</div>
          <p className="signin-quote">&ldquo;Last time the numbers came late. Lead with the result this round, then tell me how.&rdquo;</p>
          <p style={{ fontSize: 15, lineHeight: 1.6, color: "var(--on-room-2)" }}>
            With an account, the interviewer opens with what you need to work on. Guests start fresh every time.
          </p>
        </div>
        <ul className="signin-perks">
          {PERKS.map((p) => (
            <li key={p}><Check size={16} strokeWidth={2.4} color="var(--good-bright)" aria-hidden="true" />{p}</li>
          ))}
        </ul>
      </aside>

      <main className="signin-main">
        <div className="rise" style={{ width: "100%", maxWidth: 420 }}>
          <p className="kicker" style={{ marginBottom: 16 }}>Welcome</p>
          <h1 className="signin-title">{provider === "password" && mode === "signup" ? "Create your account." : "Sign in to keep your progress."}</h1>

          {provider === "clerk" ? (
            <>
              <p className="signin-lede">One click with Google. We never see your password.</p>
              <button type="button" className="btn b-line btn-block google-btn" onClick={() => openAuth("login")} disabled={!ready}>
                <GoogleIcon />Continue with Google
              </button>
            </>
          ) : (
            <>
              <p className="signin-lede">Use your email and a password. Passwords are stored hashed, never in plain text.</p>
              {acceptSession && <PasswordAuthForm apiBaseUrl={apiBaseUrl} mode={mode} onModeChange={setMode} onAuthed={acceptSession} />}
            </>
          )}

          <div className="or"><span />or<span /></div>
          <Link className="btn b-dashed btn-block" to="/prepare">Practise as a guest</Link>
          <p className="hint" style={{ marginTop: 20, textAlign: "center" }}>Guest interviews aren't saved and don't build a notebook.</p>
        </div>
      </main>
    </div>
  );
}
