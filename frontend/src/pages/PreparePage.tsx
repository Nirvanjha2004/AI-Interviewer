import { useState } from "react";
import { Link } from "react-router";
import { SetupForm } from "../components/SetupForm";
import { InterviewPlan } from "../lib/interviewApi";
import { useSession } from "../lib/session";

export function PreparePage() {
  const { apiBaseUrl, token, user, ready, openAuth } = useSession();
  const [plan, setPlan] = useState<InterviewPlan | null>(null);

  return (
    <section className="section page">
      <p className="kicker left">01 · Prepare</p>
      <h1 className="display">Start from your story.</h1>

      {ready && !user && (
        <p className="muted-note page-note">
          Practising as a guest. Your interview works the same, but nothing is saved.{" "}
          <button type="button" className="link-btn" onClick={() => openAuth("signup")}>
            Create an account
          </button>{" "}
          to keep your scores and a coaching notebook.
        </p>
      )}

      <SetupForm apiBaseUrl={apiBaseUrl} token={token} plan={plan} disabled={!ready} onPlanReady={setPlan} />

      {plan?.coaching_note && (
        <p className="memory-note" role="note">
          <strong>Welcome back.</strong> {plan.coaching_note}
        </p>
      )}

      {plan && (
        <div className="page-actions">
          <Link className="btn-ink lg" to={`/interview/${encodeURIComponent(plan.plan_id)}`} state={{ plan }}>
            Enter the interview room
          </Link>
        </div>
      )}
    </section>
  );
}
