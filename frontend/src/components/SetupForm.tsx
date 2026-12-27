import React, { useState } from "react";
import { InterviewPlan, prepareInterviewPlan } from "../lib/interviewApi";

const SAMPLE_RESUME = `Alex Chen - Backend Software Engineer
Experience:
- Built Payment Retry Service in Python and FastAPI handling 10k req/min.
- Scaled PostgreSQL indexing and Redis caching to cut p95 latency by 60%.
- Led Docker & Kubernetes rollout with automated CI/CD observability.`;

const SAMPLE_JD = `Senior Backend Engineer
Requirements:
- Strong Python and FastAPI microservices design.
- Deep PostgreSQL query optimization and Redis caching strategies.
- Experience designing reliable distributed systems and rate limiting.`;

interface SetupFormProps {
  apiBaseUrl: string;
  /** Login token, so the plan is personalised from the coaching notebook. */
  token?: string | null;
  plan: InterviewPlan | null;
  disabled: boolean;
  /** Collapse to a one-line summary while the call is running. */
  compact?: boolean;
  onPlanReady: (plan: InterviewPlan) => void;
}

export function SetupForm({
  apiBaseUrl,
  token = null,
  plan,
  disabled,
  compact = false,
  onPlanReady,
}: SetupFormProps) {
  const [resumeText, setResumeText] = useState("");
  const [resumeFile, setResumeFile] = useState<File | null>(null);
  const [jdText, setJdText] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSample = () => {
    setResumeFile(null);
    setResumeText(SAMPLE_RESUME);
    setJdText(SAMPLE_JD);
    setError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const prepared = await prepareInterviewPlan({
        apiBaseUrl,
        token,
        jdText,
        resumeText,
        resumeFile,
      });
      onPlanReady(prepared);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate prep sheet.");
    } finally {
      setLoading(false);
    }
  };

  if (compact && plan) {
    return (
      <section className="card setup-card" aria-label="Interview grounding">
        <div className="grounded-summary">
          <span className="eyebrow">Grounded in</span>
          <strong>{plan.candidate_name}</strong>
          <span>· {plan.role_title}</span>
          {plan.jd_skills.slice(0, 5).map((skill) => (
            <span key={skill} className="chip">{skill}</span>
          ))}
        </div>
      </section>
    );
  }

  return (
    <section className="card setup-card">
      <div className="card-head">
        <div>
          <h2>
            Step 1 · <em>Ground</em> the interview
          </h2>
          <p>
            Add your resume and the job description so every question is about
            your background and this role.
          </p>
        </div>
        <button
          type="button"
          className="btn-secondary"
          onClick={loadSample}
          disabled={disabled || loading}
        >
          Try a sample
        </button>
      </div>

      <form className="setup-grid" onSubmit={handleSubmit}>
        <div className="field-group">
          <label htmlFor="resume-file">Resume (PDF or TXT, or paste below)</label>
          <input
            id="resume-file"
            type="file"
            accept=".pdf,.txt,.md"
            disabled={disabled || loading}
            onChange={(e) => setResumeFile(e.target.files?.[0] ?? null)}
          />
          <textarea
            rows={4}
            placeholder="Or paste your resume text here…"
            value={resumeText}
            onChange={(e) => setResumeText(e.target.value)}
            disabled={disabled || loading || Boolean(resumeFile)}
          />
        </div>

        <div className="field-group">
          <label htmlFor="jd-text">Job description</label>
          <textarea
            id="jd-text"
            rows={6}
            placeholder="Paste the job description here…"
            value={jdText}
            onChange={(e) => setJdText(e.target.value)}
            disabled={disabled || loading}
          />
        </div>

        <div className="setup-actions">
          <button
            type="submit"
            className="btn-primary"
            disabled={
              disabled ||
              loading ||
              !jdText.trim() ||
              (!resumeFile && !resumeText.trim())
            }
          >
            {loading ? "Preparing…" : plan ? "Regenerate prep sheet" : "Generate prep sheet"}
          </button>
          {error && <span className="error-text">{error}</span>}
        </div>
      </form>

      {plan && (
        <div className="prep-preview">
          <div className="prep-meta">
            <strong>Prep sheet ready:</strong> {plan.candidate_name} ·{" "}
            {plan.role_title}
          </div>
          <div className="skill-chips">
            {plan.jd_skills.map((skill) => (
              <span key={skill} className="chip">
                {skill}
              </span>
            ))}
          </div>
          <ol className="prep-questions">
            {plan.core_questions.map((q) => (
              <li key={q.topic}>
                <strong>{q.topic}:</strong> {q.question}
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  );
}
