import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { AlertCircle, ArrowRight, Play, RotateCcw } from "lucide-react";
import { AppShell } from "../components/Layout";
import { OrderedQuestion, QuestionList } from "../components/prepare/QuestionList";
import { ResumeInput, ResumeMode } from "../components/prepare/ResumeInput";
import { InterviewPlan, prepareInterviewPlan, reorderPlanQuestions } from "../lib/interviewApi";
import { useSession } from "../lib/session";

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

const LOAD_STEPS = ["Reading your resume", "Matching skills to the role", "Writing your questions"];

function Progress({ step }: { step: number }) {
  return (
    <ol aria-label="Progress" className="progress-steps">
      {["Materials", "Prep sheet", "Interview"].map((label, k) => (
        <li key={label} className={k < step ? "done" : k === step ? "now" : ""} aria-current={k === step ? "step" : undefined}>
          <span>{k + 1}</span>{label}
        </li>
      ))}
    </ol>
  );
}

function Loading() {
  const [step, setStep] = useState(0);
  useEffect(() => {
    const id = window.setInterval(() => setStep((s) => Math.min(s + 1, LOAD_STEPS.length - 1)), 900);
    return () => window.clearInterval(id);
  }, []);
  return (
    <div role="status" aria-live="polite" className="prep-loading">
      <div className="panel" style={{ flex: "1 1 300px", padding: 28 }}>
        {LOAD_STEPS.map((label, k) => (
          <div key={label} className={`load-step ${k < step ? "done" : k === step ? "now" : ""}`}><span />{label}</div>
        ))}
      </div>
      <div style={{ flex: "999 1 520px", display: "flex", flexDirection: "column", gap: 12 }} aria-hidden="true">
        <div className="skel" style={{ height: 28, width: "46%" }} />
        <div className="skel" style={{ height: 16, width: "70%" }} />
        <div className="skel" style={{ height: 76, marginTop: 12 }} />
        <div className="skel" style={{ height: 76 }} />
        <div className="skel" style={{ height: 76 }} />
      </div>
    </div>
  );
}

export function PreparePage() {
  const { apiBaseUrl, token, user, ready, openAuth } = useSession();
  const navigate = useNavigate();
  const [mode, setMode] = useState<ResumeMode>("upload");
  const [file, setFile] = useState<File | null>(null);
  const [resume, setResume] = useState("");
  const [jd, setJd] = useState("");
  const [tried, setTried] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [plan, setPlan] = useState<InterviewPlan | null>(null);
  const [questions, setQuestions] = useState<OrderedQuestion[]>([]);
  const [starting, setStarting] = useState(false);

  const hasResume = mode === "upload" ? Boolean(file) : resume.trim().length > 0;
  const hasJd = jd.trim().length > 0;
  const original = plan?.core_questions.map((q, key) => ({ ...q, key })) ?? [];
  const changed = questions.map((q) => q.key).join() !== original.map((q) => q.key).join();

  const sample = () => {
    setMode("paste");
    setFile(null);
    setResume(SAMPLE_RESUME);
    setJd(SAMPLE_JD);
    setTried(false);
    setError(null);
  };

  const generate = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!hasResume || !hasJd) return setTried(true);
    setLoading(true);
    try {
      const made = await prepareInterviewPlan({
        apiBaseUrl, token, jdText: jd,
        resumeText: mode === "paste" ? resume : undefined,
        resumeFile: mode === "upload" ? file : null,
      });
      setPlan(made);
      setQuestions(made.core_questions.map((q, key) => ({ ...q, key })));
      window.scrollTo?.({ top: 0, behavior: "smooth" });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate the prep sheet.");
    } finally {
      setLoading(false);
    }
  };

  const start = async () => {
    if (!plan) return;
    setError(null);
    setStarting(true);
    try {
      // Only talk to the server if the order changed; the interview socket reads the saved plan.
      const saved = changed ? await reorderPlanQuestions(apiBaseUrl, plan.plan_id, questions.map((q) => q.key), token) : plan;
      navigate(`/interview/${encodeURIComponent(saved.plan_id)}`, { state: { plan: saved } });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the question order.");
      setStarting(false);
    }
  };

  const stage = plan ? 1 : 0;

  return (
    <AppShell>
      <nav aria-label="Breadcrumb" className="breadcrumb">
        <Link to={user ? "/dashboard" : "/"}>{user ? "Dashboard" : "Home"}</Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page">New interview</span>
      </nav>

      <div className="page-head">
        <div>
          <p className="kicker sig" style={{ marginBottom: 14 }}>01 · Prepare</p>
          <h1 className="display-1 page-title">{plan ? "Your prep sheet is ready." : "Ground the interview in your story."}</h1>
        </div>
        <Progress step={stage} />
      </div>

      {ready && !user && !plan && (
        <p className="guest-note">
          Practising as a guest. Your interview works the same, but nothing is saved.{" "}
          <button type="button" className="link-btn" onClick={() => openAuth("signup")}>Create an account</button>{" "}
          to keep your scores and a coaching notebook.
        </p>
      )}

      {error && !plan && (
        <div className="alert bad rise-fast" role="alert" style={{ marginBottom: 20 }}>
          <AlertCircle size={18} aria-hidden="true" /><span>{error}</span>
        </div>
      )}

      {!plan && loading && <Loading />}

      {!plan && !loading && (
        <form onSubmit={generate} className="prep-form rise" noValidate>
          <ResumeInput
            mode={mode}
            onMode={setMode}
            file={file}
            onFile={setFile}
            text={resume}
            onText={setResume}
            invalid={tried && !hasResume}
            disabled={!ready}
          />
          <section aria-labelledby="jd-h" className="panel prep-panel" style={{ display: "flex", flexDirection: "column" }}>
            <div className="prep-panel-head">
              <h2 id="jd-h" className="h-card">The job description</h2>
              <span className="mono hint" style={{ fontSize: 12 }}>{jd.length.toLocaleString()} characters</span>
            </div>
            <label className="sr-only" htmlFor="jd-text">Job description</label>
            <textarea
              id="jd-text"
              className="field scroll"
              rows={9}
              placeholder="Paste the full posting: title, responsibilities and requirements."
              value={jd}
              onChange={(e) => setJd(e.target.value)}
              aria-invalid={tried && !hasJd}
              disabled={!ready}
              style={{ flex: 1, minHeight: 236 }}
            />
            {tried && !hasJd && <p role="alert" className="field-error">Paste the job description so questions match the role.</p>}
          </section>
          <div className="prep-actions">
            <button type="submit" className="btn b-ink" disabled={!ready}>Generate prep sheet<ArrowRight size={16} aria-hidden="true" /></button>
            <button type="button" className="btn b-line" onClick={sample} disabled={!ready}>Try a sample</button>
            <span style={{ flex: 1 }} />
            <Link className="nl" to="/interview">Skip and take a freeform call</Link>
          </div>
        </form>
      )}

      {plan && (
        <div className="sheet">
          <aside className="sheet-side rise">
            <div className="panel" style={{ padding: 24 }}>
              <div className="kicker" style={{ marginBottom: 12 }}>Grounded in</div>
              <div style={{ font: "600 22px/1.15 var(--display)" }}>{plan.candidate_name || "Your resume"}</div>
              <div style={{ color: "var(--ink-2)", marginTop: 4, fontSize: 15 }}>{plan.role_title}</div>
              {plan.jd_skills.length > 0 && (
                <div className="chip-wrap">{plan.jd_skills.map((s) => <span key={s} className="badge muted">{s}</span>)}</div>
              )}
              {plan.resume_highlights.length > 0 && (
                <>
                  <div className="kicker" style={{ margin: "24px 0 10px" }}>Resume highlights</div>
                  <ul className="plain-list">{plan.resume_highlights.map((h) => <li key={h}>{h}</li>)}</ul>
                </>
              )}
            </div>
            {plan.coaching_note && (
              <div className="note-dark" role="note">
                <div className="mono" style={{ fontSize: 11, color: "var(--signal-bright)", marginBottom: 8 }}>FROM YOUR NOTEBOOK</div>
                {plan.coaching_note}
              </div>
            )}
          </aside>

          <section aria-labelledby="q-h" className="sheet-main rise" style={{ animationDelay: ".08s" }}>
            <div className="sheet-main-head">
              <h2 id="q-h" className="h-card">Core questions <span style={{ color: "var(--ink-3)", fontWeight: 500 }}>({questions.length})</span></h2>
              <span className="hint">Drag to set the order they're asked in.</span>
            </div>
            {questions.length > 0 ? (
              <QuestionList items={questions} onChange={setQuestions} />
            ) : (
              <div className="empty-dashed">This prep sheet has no core questions. The interview will use general ones.</div>
            )}
            {error && (
              <div className="alert bad rise-fast" role="alert" style={{ marginTop: 20 }}>
                <AlertCircle size={18} aria-hidden="true" /><span>{error}</span>
              </div>
            )}
            <div className="prep-actions" style={{ marginTop: 20 }}>
              <button type="button" className="btn b-sig" onClick={() => void start()} disabled={starting}>
                <Play size={14} fill="currentColor" aria-hidden="true" />{starting ? "Saving…" : "Start interview"}
              </button>
              <button type="button" className="btn b-line" onClick={() => { setPlan(null); setError(null); }}>Edit materials</button>
              {changed && (
                <button type="button" className="btn b-ghost" onClick={() => setQuestions(original)}>
                  <RotateCcw size={15} aria-hidden="true" />Reset order
                </button>
              )}
              <span className="hint">Answer out loud, or type if your mic is off</span>
            </div>
          </section>
        </div>
      )}
    </AppShell>
  );
}
