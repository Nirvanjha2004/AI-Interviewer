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
  plan: InterviewPlan | null;
  disabled: boolean;
  onPlanReady: (plan: InterviewPlan) => void;
}

export function SetupForm({
  apiBaseUrl,
  plan,
  disabled,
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

  return (
    <section className="setup-card">
      <div className="setup-header">
        <div>
          <h2>Interview Grounding (Resume + Job Description)</h2>
          <p>
            Upload a PDF/TXT resume or paste text so the Interviewer & Silent
            Scorer tailor questions to your background.
          </p>
        </div>
        <button
          type="button"
          className="btn-secondary"
          onClick={loadSample}
          disabled={disabled || loading}
        >
          Load Sample Resume & JD
        </button>
      </div>

      <form className="setup-grid" onSubmit={handleSubmit}>
        <div className="field-group">
          <label htmlFor="resume-file">Resume (PDF/TXT file or paste below)</label>
          <input
            id="resume-file"
            type="file"
            accept=".pdf,.txt,.md"
            disabled={disabled || loading}
            onChange={(e) => setResumeFile(e.target.files?.[0] ?? null)}
          />
          <textarea
            rows={4}
            placeholder="Or paste your resume text here..."
            value={resumeText}
            onChange={(e) => setResumeText(e.target.value)}
            disabled={disabled || loading || Boolean(resumeFile)}
          />
        </div>

        <div className="field-group">
          <label htmlFor="jd-text">Target Job Description</label>
          <textarea
            id="jd-text"
            rows={6}
            placeholder="Paste the Job Description here..."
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
            {loading ? "Generating Prep Sheet..." : "Generate Interview Prep Sheet"}
          </button>
          {error && <span className="error-text">{error}</span>}
        </div>
      </form>

      {plan && (
        <div className="prep-preview">
          <div className="prep-meta">
            <strong>Prep Sheet Ready:</strong> {plan.candidate_name} ·{" "}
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
