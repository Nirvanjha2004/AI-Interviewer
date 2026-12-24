import { useState } from "react";
import { FinalScorecard, TurnEvaluation } from "../lib/interviewApi";
import { ScoreRing } from "./ScoreRing";

function Meter({ label, value }: { label: string; value: number }) {
  return (
    <div className="meter-row">
      <span>{label}</span>
      <div className="meter" role="meter" aria-valuemin={0} aria-valuemax={5} aria-valuenow={value} aria-label={`${label} ${value} of 5`}>
        <i className={value <= 2 ? "low" : ""} style={{ width: `${(value / 5) * 100}%` }} />
      </div>
      <b>{value}</b>
    </div>
  );
}

export function verdictOf(recommendation: string): string {
  return recommendation.split(/\s[—-]\s/)[0] || recommendation;
}

export function verdictDetail(recommendation: string): string {
  return recommendation.split(/\s[—-]\s/).slice(1).join(" — ");
}

export function ReportCard({ scorecard }: { scorecard: FinalScorecard }) {
  const workOn = scorecard.weak_areas.slice(0, 3);
  return (
    <section className="card report" aria-label="Final interview report">
      <div className="eyebrow">Your debrief · {scorecard.role_title}</div>
      <div className="report-top" style={{ marginTop: 10 }}>
        <ScoreRing value={scorecard.overall_score} />
        <div>
          <div className="verdict">{verdictOf(scorecard.recommendation)}</div>
          <p className="muted-note">{scorecard.turns_evaluated} answers evaluated</p>
        </div>
      </div>
      {verdictDetail(scorecard.recommendation) && (
        <p className="muted-note" style={{ marginTop: 10 }}>{verdictDetail(scorecard.recommendation)}</p>
      )}
      <div className="report-bars">
        <Meter label="Depth" value={Math.round(scorecard.avg_technical_depth * 10) / 10} />
        <Meter label="Clarity" value={Math.round(scorecard.avg_clarity * 10) / 10} />
        <Meter label="Role fit" value={Math.round(scorecard.avg_role_alignment * 10) / 10} />
      </div>
      <div className="report-cols">
        <div>
          <h4>What worked</h4>
          <ul>
            {scorecard.strengths.length > 0 ? (
              scorecard.strengths.map((s) => <li key={s}>{s}</li>)
            ) : (
              <li>Keep adding concrete metrics and trade-offs.</li>
            )}
          </ul>
        </div>
        <div>
          <h4>Work on next</h4>
          <ul>
            {workOn.length > 0 ? workOn.map((w) => <li key={w}>{w}</li>) : <li>No major weak spots flagged this session.</li>}
          </ul>
        </div>
      </div>
    </section>
  );
}

export function CoachPanel({ evaluations }: { evaluations: TurnEvaluation[] }) {
  const [open, setOpen] = useState(true);
  return (
    <section className="card scorer-card">
      <div className="scorer-header">
        <div>
          <h3>Live coach</h3>
          <p>Graded in the background, so it never slows the voice.</p>
        </div>
        <button type="button" className="btn-ghost" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
          {open ? "Hide" : `Show (${evaluations.length})`}
        </button>
      </div>

      {open && (
        <div className="scorer-body">
          {evaluations.length === 0 ? (
            <p className="muted-note">Rubric scores show up here right after your first answer.</p>
          ) : (
            <div className="eval-list">
              {[...evaluations].reverse().map((ev) => (
                <div key={ev.turn_id} className="eval-row">
                  <div className="eval-row-top">
                    <strong>{ev.topic}</strong>
                    <span className="chip">Turn {ev.turn_id}</span>
                  </div>
                  <div className="eval-scores">
                    <Meter label="Depth" value={ev.technical_depth} />
                    <Meter label="Clarity" value={ev.clarity} />
                    <Meter label="Role fit" value={ev.role_alignment} />
                  </div>
                  {ev.prompt_injection_detected && <span className="badge barge">Injection blocked</span>}
                  <p className="whisper-note">
                    <em>Whisper to interviewer</em>
                    {ev.whisper_to_interviewer}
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
