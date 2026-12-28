import { Link } from "react-router";

const STEPS = [
  {
    n: "01",
    title: "Prepare",
    body: "Add your resume and the job description. Every question is about your background and this role.",
  },
  {
    n: "02",
    title: "Perform",
    body: "Answer out loud in a live call. Interrupt any time, or type if your mic is off.",
  },
  {
    n: "03",
    title: "Review",
    body: "Get a score, a verdict and the three things to work on. Your notebook remembers them for next time.",
  },
];

export function HomePage() {
  return (
    <>
      <header className="hero" id="top">
        <p className="kicker">Voice mock interviews · resume-grounded · remembers your gaps</p>
        <h1>
          Rehearse now. <em>Get the callback.</em>
        </h1>
        <p className="lede">
          An AI interviewer that reads your resume, asks the follow-up you were hoping to avoid,
          grades you quietly in the background and remembers what to drill next time.
        </p>
        <div className="hero-cta">
          <Link className="btn-ink lg" to="/prepare">
            Start a mock interview
          </Link>
          <Link className="btn-line lg" to="/interview">
            Try a freeform call
          </Link>
        </div>
        <ul className="hero-meta">
          <li>Voice, with barge-in</li>
          <li>Live rubric scoring</li>
          <li>Prompt-injection guard</li>
          <li>Private coaching notebook</li>
        </ul>
      </header>

      <section className="section" aria-label="How it works">
        <ol className="steps">
          {STEPS.map((s) => (
            <li key={s.n} className="card step">
              <span className="kicker left">{s.n}</span>
              <h3>{s.title}</h3>
              <p>{s.body}</p>
            </li>
          ))}
        </ol>
      </section>
    </>
  );
}
