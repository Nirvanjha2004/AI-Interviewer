import { Link } from "react-router";
import { InterviewHistory } from "../components/InterviewHistory";
import { MemoryProfilePanel } from "../components/MemoryProfilePanel";
import { useSession } from "../lib/session";

export function DashboardPage() {
  const { apiBaseUrl, token, user, ready, openAuth } = useSession();

  if (!ready) {
    return (
      <section className="section page">
        <p className="muted-note" role="status">Loading…</p>
      </section>
    );
  }

  if (!user) {
    return (
      <section className="section page">
        <p className="kicker left">Dashboard</p>
        <h1 className="display">Your progress lives here.</h1>
        <p className="muted-note">
          Log in to see your past interviews and the coaching notebook that remembers what to drill next.
        </p>
        <div className="page-actions">
          <button type="button" className="btn-ink" onClick={() => openAuth("login")}>
            Log in
          </button>
          <button type="button" className="btn-line" onClick={() => openAuth("signup")}>
            Create an account
          </button>
        </div>
      </section>
    );
  }

  return (
    <section className="section page">
      <div className="page-head">
        <div>
          <p className="kicker left">Dashboard</p>
          <h1 className="display">Know exactly what to fix.</h1>
        </div>
        <Link className="btn-ink" to="/prepare">
          New interview
        </Link>
      </div>
      <div className="review-grid">
        <div className="review-main">
          <InterviewHistory apiBaseUrl={apiBaseUrl} token={token} refreshKey={0} />
        </div>
        <div className="review-side">
          <MemoryProfilePanel
            apiBaseUrl={apiBaseUrl}
            token={token}
            onLoginClick={() => openAuth("signup")}
            refreshKey={0}
          />
        </div>
      </div>
    </section>
  );
}
