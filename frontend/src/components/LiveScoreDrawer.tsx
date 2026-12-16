import { useState } from "react";
import { FinalScorecard, TurnEvaluation } from "../lib/interviewApi";

interface LiveScoreDrawerProps {
  evaluations: TurnEvaluation[];
  scorecard: FinalScorecard | null;
}

export function LiveScoreDrawer({
  evaluations,
  scorecard,
}: LiveScoreDrawerProps) {
  const [open, setOpen] = useState(true);

  return (
    <section className="scorer-card">
      <div className="scorer-header">
        <div>
          <h3>Silent Scorer Agent (Async · 0ms Voice Lag)</h3>
          <p>
            Grades technical depth, clarity & role alignment in the background
            and whispers follow-up hints to the Interviewer.
          </p>
        </div>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => setOpen((v) => !v)}
        >
          {open ? "Hide Coach Notes" : `Show Coach Notes (${evaluations.length})`}
        </button>
      </div>

      {open && (
        <div className="scorer-body">
          {scorecard && (
            <div className="scorecard-banner">
              <div className="scorecard-top">
                <strong>
                  Final Interview Report Card — {scorecard.candidate_name} (
                  {scorecard.role_title})
                </strong>
                <span className="badge fast">
                  Overall: {scorecard.overall_score.toFixed(1)} / 5.0
                </span>
              </div>
              <p className="scorecard-rec">{scorecard.recommendation}</p>
              <div className="scorecard-cols">
                <div>
                  <strong>Strengths</strong>
                  <ul>
                    {scorecard.strengths.length > 0 ? (
                      scorecard.strengths.map((s) => <li key={s}>{s}</li>)
                    ) : (
                      <li>Keep adding concrete metrics and trade-offs.</li>
                    )}
                  </ul>
                </div>
                <div>
                  <strong>Areas to Sharpen</strong>
                  <ul>
                    {scorecard.weak_areas.length > 0 ? (
                      scorecard.weak_areas.map((w) => <li key={w}>{w}</li>)
                    ) : (
                      <li>No major weak spots flagged this session!</li>
                    )}
                  </ul>
                </div>
              </div>
            </div>
          )}

          {evaluations.length === 0 ? (
            <p className="muted-note">
              Background rubric evaluations will appear here right after your
              first spoken turn.
            </p>
          ) : (
            <div className="eval-list">
              {evaluations.map((ev) => (
                <div key={ev.turn_id} className="eval-row">
                  <div className="eval-row-top">
                    <strong>
                      Turn #{ev.turn_id} · {ev.topic}
                    </strong>
                    <div className="eval-scores">
                      <span className="chip">Depth {ev.technical_depth}/5</span>
                      <span className="chip">Clarity {ev.clarity}/5</span>
                      <span className="chip">Role {ev.role_alignment}/5</span>
                      {ev.prompt_injection_detected && (
                        <span className="badge barge">Injection Blocked</span>
                      )}
                    </div>
                  </div>
                  <p className="whisper-note">
                    <em>Whisper to Interviewer:</em> {ev.whisper_to_interviewer}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
