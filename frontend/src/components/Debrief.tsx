import { ReactNode, useState } from "react";
import { ChevronDown } from "lucide-react";
import { scoreTone, verdictDetail, verdictOf, verdictTone } from "../lib/format";
import { useProgress } from "../lib/hooks";
import { FinalScorecard, formatUsdCost, LLMCallTelemetry, summarizeGatewayCalls, TurnEvaluation } from "../lib/interviewApi";

const STAGE_NAME: Record<string, string> = { intro: "Intro", core_questions: "Core question", follow_up: "Follow-up", wrap_up: "Wrap-up" };
const CIRC = 2 * Math.PI * 80;

export function ScoreRing({ value, k }: { value: number; k: number }) {
  return (
    <div className="score-ring">
      <svg width="184" height="184" viewBox="0 0 184 184" role="img" aria-label={`Overall score ${value.toFixed(1)} out of 5`}>
        <circle cx="92" cy="92" r="80" fill="none" stroke="var(--line-2)" strokeWidth="10" />
        <circle
          cx="92" cy="92" r="80" fill="none" stroke="var(--ink)" strokeWidth="10" strokeLinecap="round"
          strokeDasharray={CIRC} strokeDashoffset={CIRC * (1 - (Math.max(0, Math.min(5, value)) / 5) * k)} transform="rotate(-90 92 92)"
        />
      </svg>
      <div className="score-ring-label" aria-hidden="true">
        <div>
          <div className="score-ring-num">{(value * k).toFixed(1)}</div>
          <div className="mono hint" style={{ fontSize: 12, marginTop: 6 }}>OUT OF 5</div>
        </div>
      </div>
    </div>
  );
}

function Bar({ label, value, k }: { label: string; value: number; k: number }) {
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 14, marginBottom: 8 }}>
        <span>{label}</span><span className="mono">{value.toFixed(1)}</span>
      </div>
      <div className="meter" role="meter" aria-valuemin={0} aria-valuemax={5} aria-valuenow={value} aria-label={`${label} ${value.toFixed(1)} of 5`}>
        <i style={{ width: `${(value / 5) * 100 * k}%` }} />
      </div>
    </div>
  );
}

function Numbered({ items, empty }: { items: string[]; empty: string }) {
  const list = items.length > 0 ? items : [empty];
  return (
    <ol className="numbered">
      {list.map((t, i) => (
        <li key={t}><span className="mono">{String(i + 1).padStart(2, "0")}</span>{t}</li>
      ))}
    </ol>
  );
}

function AnswerRow({ ev, n, open, onToggle }: { ev: TurnEvaluation; n: number; open: boolean; onToggle: () => void }) {
  const scores: [string, number][] = [["Depth", ev.technical_depth], ["Clarity", ev.clarity], ["Role fit", ev.role_alignment]];
  return (
    <div className="answer">
      <button type="button" className="row-btn answer-btn" aria-expanded={open} onClick={onToggle}>
        <span className="mono hint" style={{ fontSize: 12, width: 24 }}>{String(n).padStart(2, "0")}</span>
        <span style={{ flex: "1 1 200px", minWidth: 0 }}>
          <span style={{ display: "block", fontWeight: 600, fontSize: 15 }}>{ev.topic}</span>
          <span className="hint" style={{ display: "block", marginTop: 2 }}>{STAGE_NAME[ev.stage] ?? ev.stage}</span>
        </span>
        <span style={{ display: "flex", gap: 6 }}>
          {scores.map(([k, v]) => (
            <span key={k} className={`score-chip ${scoreTone(v)} tip`} aria-label={`${k} ${v} of 5`}>{v}<span className="tip-b">{k}</span></span>
          ))}
        </span>
        {ev.prompt_injection_detected && <span className="badge bad">Injection blocked</span>}
        {ev.needs_probe && !ev.prompt_injection_detected && <span className="badge bad">Probe needed</span>}
        <ChevronDown size={16} className={`caret ${open ? "up" : ""}`} aria-hidden="true" />
      </button>
      {open && (
        <div className="answer-body rise-fast">
          {ev.detected_weak_area && (
            <div style={{ flex: "2 1 300px" }}>
              <div className="kicker" style={{ marginBottom: 8 }}>Weak spot</div>
              <p style={{ fontSize: 15, lineHeight: 1.6, color: "var(--ink-2)" }}>{ev.detected_weak_area}</p>
            </div>
          )}
          <div className="coach-note">
            <div className="mono" style={{ fontSize: 11, color: "var(--signal)", marginBottom: 6 }}>COACH NOTE</div>
            <p style={{ fontSize: 14, lineHeight: 1.5 }}>{ev.whisper_to_interviewer || "No note on this answer."}</p>
          </div>
        </div>
      )}
    </div>
  );
}

function CallDetails({ calls, extra }: { calls: LLMCallTelemetry[]; extra?: ReactNode }) {
  const summary = summarizeGatewayCalls(calls);
  const byRole = new Map<string, LLMCallTelemetry[]>();
  calls.forEach((c) => byRole.set(c.agent_role, [...(byRole.get(c.agent_role) ?? []), c]));
  const rows = [...byRole.entries()].map(([role, cs]) => ({
    role,
    n: cs.length,
    tokens: cs.reduce((a, c) => a + c.tokens_in + c.tokens_out, 0),
    ttft: Math.round(cs.reduce((a, c) => a + c.ttft_ms, 0) / cs.length),
    cost: cs.reduce((a, c) => a + c.cost_usd, 0),
  }));
  return (
    <div className="split" style={{ gap: 24 }}>
      <div style={{ flex: "999 1 560px", minWidth: 0 }}>
        {rows.length === 0 ? (
          <div className="empty-dashed">No model calls recorded for this call.</div>
        ) : (
          <div className="table-box scroll">
            <table className="t" style={{ minWidth: 560 }}>
              <thead><tr><th scope="col" style={{ width: "28%" }}>Agent</th><th scope="col" style={{ width: "18%" }}>Calls</th><th scope="col" style={{ width: "18%" }}>Tokens</th><th scope="col" style={{ width: "18%" }}>Avg first token</th><th scope="col" style={{ width: "18%" }}>Cost</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.role}><td style={{ textTransform: "capitalize" }}>{r.role.replace(/_/g, " ")}</td><td className="mono">{r.n}</td><td className="mono">{r.tokens.toLocaleString()}</td><td className="mono">{r.ttft} ms</td><td className="mono">{formatUsdCost(r.cost)}</td></tr>
                ))}
              </tbody>
              <tfoot><tr><td>Total</td><td className="mono">{calls.length}</td><td className="mono">{summary.totalTokens.toLocaleString()}</td><td><br /></td><td className="mono">{formatUsdCost(summary.totalCostUsd)}</td></tr></tfoot>
            </table>
          </div>
        )}
      </div>
      <dl className="facts">
        <div><dt>Backup provider used</dt><dd className="mono">{summary.fallbackCount} {summary.fallbackCount === 1 ? "turn" : "turns"}</dd></div>
        <div><dt>Retries</dt><dd className="mono">{summary.totalRetries}</dd></div>
        <div><dt>Last provider</dt><dd className="mono">{summary.lastProvider}</dd></div>
        {extra}
      </dl>
    </div>
  );
}

interface DebriefProps {
  scorecard: FinalScorecard;
  /** Mono line above the title, e.g. "DEC 28, 2026 · 6 ANSWERS". */
  meta: string;
  actions?: ReactNode;
  aside?: ReactNode;
  calls?: LLMCallTelemetry[];
  callExtra?: ReactNode;
  userTurns?: string[];
}

/** Score, verdict and the answer-by-answer breakdown. Used live after a call and on a saved interview. */
export function Debrief({ scorecard, meta, actions, aside, calls, callExtra, userTurns }: DebriefProps) {
  const k = useProgress(true, 1200);
  const [tab, setTab] = useState(0);
  const evals = scorecard.turn_evaluations;
  const [open, setOpen] = useState<number[]>(() => {
    const flagged = evals.findIndex((e) => e.needs_probe);
    return flagged >= 0 ? [flagged] : [];
  });
  const tabs = ["Overview", "Answer by answer", ...(userTurns ? ["Transcript"] : []), ...(calls ? ["Call details"] : [])];
  const current = tabs[tab] ?? "Overview";
  const allOpen = evals.length > 0 && open.length === evals.length;
  const detail = verdictDetail(scorecard.recommendation);

  return (
    <div className="debrief" aria-label="Final interview report">
      <section className="report-hero">
        <ScoreRing value={scorecard.overall_score} k={k} />
        <div style={{ flex: "1 1 380px", minWidth: 0 }}>
          <div style={{ display: "flex", gap: 10, alignItems: "center", marginBottom: 14, flexWrap: "wrap" }}>
            <span className={`badge ${verdictTone(scorecard.recommendation)}`} style={{ fontSize: 12 }}>{verdictOf(scorecard.recommendation)}</span>
            <span className="mono hint" style={{ fontSize: 12 }}>{meta}</span>
          </div>
          <h1 className="report-title">{scorecard.role_title || "Interview debrief"}</h1>
          {detail && <p className="report-lede">{detail.charAt(0).toUpperCase() + detail.slice(1)}</p>}
          {actions && <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>{actions}</div>}
        </div>
        <div style={{ flex: "1 1 260px", display: "flex", flexDirection: "column", gap: 16 }}>
          <Bar label="Technical depth" value={scorecard.avg_technical_depth} k={k} />
          <Bar label="Clarity" value={scorecard.avg_clarity} k={k} />
          <Bar label="Role alignment" value={scorecard.avg_role_alignment} k={k} />
        </div>
      </section>

      <div className="tabs" role="tablist" aria-label="Debrief sections" style={{ margin: "28px 0 32px" }}>
        {tabs.map((t, i) => (
          <button key={t} type="button" role="tab" className="tab" aria-selected={tab === i} onClick={() => setTab(i)}>{t}</button>
        ))}
      </div>

      <div role="tabpanel" aria-label={current} key={current} className="rise-fast">
        {current === "Overview" && (
          <div className="split" style={{ gap: 24 }}>
            <section aria-label="What landed" style={{ flex: "1 1 340px", minWidth: 0 }}>
              <h2 className="h-card dot-head"><span className="dot" style={{ background: "var(--good)" }} />What landed</h2>
              <Numbered items={scorecard.strengths} empty="Keep adding concrete metrics and trade-offs." />
            </section>
            <section aria-label="Work on next" style={{ flex: "1 1 340px", minWidth: 0 }}>
              <h2 className="h-card dot-head"><span className="dot" style={{ background: "var(--signal)" }} />Work on next</h2>
              <Numbered items={scorecard.weak_areas.slice(0, 3)} empty="No major weak spots flagged this session." />
            </section>
            {aside}
          </div>
        )}

        {current === "Answer by answer" && (
          <>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14, flexWrap: "wrap", gap: 10 }}>
              <span className="hint" style={{ fontSize: 14 }}>Each answer graded on depth, clarity and role fit, out of 5.</span>
              {evals.length > 0 && (
                <button type="button" className="btn b-ghost btn-sm" onClick={() => setOpen(allOpen ? [] : evals.map((_, i) => i))}>{allOpen ? "Collapse all" : "Expand all"}</button>
              )}
            </div>
            {evals.length === 0 ? (
              <div className="empty-dashed">No answers were graded in this interview.</div>
            ) : (
              <div className="answers">
                {evals.map((ev, i) => (
                  <AnswerRow key={`${ev.turn_id}-${i}`} ev={ev} n={i + 1} open={open.includes(i)} onToggle={() => setOpen(open.includes(i) ? open.filter((x) => x !== i) : [...open, i])} />
                ))}
              </div>
            )}
          </>
        )}

        {current === "Transcript" && userTurns && (
          userTurns.length === 0 ? (
            <div className="empty-dashed">No answers were recorded.</div>
          ) : (
            <ol className="numbered transcript-list">
              {userTurns.map((t, i) => <li key={i}><span className="mono">{String(i + 1).padStart(2, "0")}</span>{t}</li>)}
            </ol>
          )
        )}

        {current === "Call details" && calls && <CallDetails calls={calls} extra={callExtra} />}
      </div>
    </div>
  );
}
