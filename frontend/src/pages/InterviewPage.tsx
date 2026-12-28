import { FormEvent, useEffect, useState } from "react";
import { Link, useBlocker, useLocation, useParams } from "react-router";
import { AlertTriangle, ChevronLeft } from "lucide-react";
import { Debrief } from "../components/Debrief";
import { RoomStage } from "../components/RoomStage";
import { AppShell } from "../components/Layout";
import { ConfirmDialog, Drawer } from "../components/ui/Modal";
import { useToast } from "../components/ui/Toast";
import { WS_BASE_URL } from "../lib/config";
import { formatDate } from "../lib/format";
import { fetchInterviewPlan, INTERVIEW_STAGES, InterviewPlan, stageIndexOf, toggleGatewayChaos, TurnEvaluation } from "../lib/interviewApi";
import { useSession } from "../lib/session";
import { describeResponseTime } from "../lib/status";
import { useInterviewCall } from "../lib/useInterviewCall";

type PlanLoad =
  | { status: "loading" }
  | { status: "ready"; plan: InterviewPlan | null }
  | { status: "error"; message: string };

/** The prep sheet for this page: none for a freeform call, from the Prepare page, or from the server. */
function usePlan(planId: string | undefined): PlanLoad {
  const { apiBaseUrl, token, ready } = useSession();
  const passed = (useLocation().state as { plan?: InterviewPlan } | null)?.plan;
  const fromPrepare = passed && passed.plan_id === planId ? passed : null;
  const [load, setLoad] = useState<PlanLoad>(() =>
    !planId ? { status: "ready", plan: null } : fromPrepare ? { status: "ready", plan: fromPrepare } : { status: "loading" }
  );

  useEffect(() => {
    if (!planId) return setLoad({ status: "ready", plan: null });
    if (fromPrepare) return setLoad({ status: "ready", plan: fromPrepare });
    // A logged-in user's plan needs their token, so wait until the login check is done.
    if (!ready) return;
    let alive = true;
    setLoad({ status: "loading" });
    fetchInterviewPlan(apiBaseUrl, planId, token)
      .then((plan) => alive && setLoad({ status: "ready", plan }))
      .catch((err: unknown) =>
        alive && setLoad({ status: "error", message: err instanceof Error ? err.message : "Could not load this prep sheet." })
      );
    return () => {
      alive = false;
    };
    // fromPrepare only matters as "was a plan handed over"; its object identity changes every render.
  }, [apiBaseUrl, planId, token, ready, Boolean(fromPrepare)]);

  return load;
}

export function InterviewPage() {
  const { planId } = useParams();
  const load = usePlan(planId);

  if (load.status === "loading") {
    return (
      <div className="room-page">
        <div className="room-loading" role="status">
          <span className="spinner-lg spin" aria-hidden="true" />
          Loading your prep sheet…
        </div>
      </div>
    );
  }
  if (load.status === "error") {
    return (
      <AppShell>
        <div className="empty-page rise">
          <p className="kicker sig">02 · Perform</p>
          <h1 className="display-1">This room is closed.</h1>
          <p role="alert" className="empty-page-text">{load.message}</p>
          <Link className="btn b-ink" to="/prepare">Make a new prep sheet</Link>
        </div>
      </AppShell>
    );
  }
  // key: a different plan gets a fresh call, never the old one's transcript.
  return <InterviewRoom key={load.plan?.plan_id ?? "freeform"} plan={load.plan} />;
}

function Scores({ ev }: { ev: TurnEvaluation }) {
  return (
    <div className="coach-card rise">
      <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 12, gap: 10 }}>
        <strong style={{ fontSize: 14 }}>{ev.topic}</strong><span className="mono hint" style={{ fontSize: 12 }}>turn {ev.turn_id}</span>
      </div>
      <div className="coach-scores">
        {([["Depth", ev.technical_depth], ["Clarity", ev.clarity], ["Role fit", ev.role_alignment]] as const).map(([k, v]) => (
          <div key={k}><div className="mono" style={{ fontSize: 20, fontWeight: 500 }}>{v}</div><div className="hint" style={{ fontSize: 12 }}>{k}</div></div>
        ))}
      </div>
      {ev.prompt_injection_detected && <span className="badge bad" style={{ marginBottom: 10 }}>Injection blocked</span>}
      <div className="coach-whisper"><span className="mono" style={{ fontSize: 11, color: "var(--signal)" }}>WHISPER · </span>{ev.whisper_to_interviewer}</div>
    </div>
  );
}

function OutageToggle() {
  const { apiBaseUrl } = useSession();
  const toast = useToast();
  const [on, setOn] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <div className="outage">
      <div style={{ flex: 1 }}>
        <div id="outage-label" style={{ fontWeight: 600, fontSize: 14 }}>Simulate a primary model outage</div>
        <div className="hint" style={{ marginTop: 4 }}>Watch the backup provider pick up the next turn. Only works when the server allows it.</div>
      </div>
      <button
        type="button"
        role="switch"
        className="switch"
        aria-checked={on}
        aria-labelledby="outage-label"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            setOn(await toggleGatewayChaos(apiBaseUrl, !on));
          } catch {
            toast("The server didn't allow an outage simulation.", { tone: "bad" });
          } finally {
            setBusy(false);
          }
        }}
      />
    </div>
  );
}

function InterviewRoom({ plan }: { plan: InterviewPlan | null }) {
  const { user } = useSession();
  const call = useInterviewCall(WS_BASE_URL, plan);
  const [devText, setDevText] = useState("");
  const [confirmEnd, setConfirmEnd] = useState(false);
  const [coachOpen, setCoachOpen] = useState(false);
  const live = call.connState === "connected" || call.connState === "connecting";

  // Leaving mid-call would hang up: ask first, inside the app and when closing the tab.
  const blocker = useBlocker(({ currentLocation, nextLocation }) => live && currentLocation.pathname !== nextLocation.pathname);
  useEffect(() => {
    if (!live) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [live]);

  const send = (e: FormEvent) => {
    e.preventDefault();
    if (call.sendText(devText)) setDevText("");
  };

  const responseTime = describeResponseTime(call.metrics);
  const lastAi = [...call.turns].reverse().find((t) => t.role === "ai");
  const totalQuestions = call.stageInfo.totalQuestions || plan?.core_questions.length || 0;
  const stageIx = stageIndexOf(call.stageInfo.stage);
  const started = call.turns.length > 0 || live;
  const graded = call.evaluations.length;

  return (
    <div className="room-page">
      <header className="room-head">
        <Link to={user ? "/dashboard" : "/"} aria-label={user ? "Back to dashboard" : "Back to home"} className="icon-btn on-room">
          <ChevronLeft size={18} aria-hidden="true" />
        </Link>
        <div style={{ minWidth: 0 }}>
          <h1 className="room-title">{plan ? plan.role_title : "Freeform practice"}</h1>
          <div className="room-sub">
            {plan ? `Grounded in ${plan.candidate_name ? `${plan.candidate_name}'s` : "your"} resume · ${plan.core_questions.length} core questions` : "General questions · no prep sheet"}
          </div>
        </div>
        <div style={{ flex: 1 }} />
        <span className={`conn ${call.connected ? "on" : ""}`}>
          <span className={`dot ${call.connected ? "tally" : ""}`} />
          {call.connected ? "Live" : call.connState === "connecting" ? "Connecting" : call.connState === "lost" ? "Dropped" : "Not connected"}
        </span>
        <span className="conn tip hide-sm" tabIndex={0}>{responseTime.label}<span className="tip-b">{responseTime.title}</span></span>
        {call.bargeInCount > 0 && <span className="conn warn">Interrupts {call.bargeInCount}</span>}
        <button type="button" className="btn b-room btn-sm" onClick={() => setCoachOpen(true)} aria-haspopup="dialog">
          Live coach{graded > 0 && <span className="count">{graded}</span>}
        </button>
      </header>

      <div role="list" aria-label="Interview stages" className="stage-rail">
        {INTERVIEW_STAGES.map((s, k) => {
          const reached = started && k <= stageIx;
          const now = call.connected && k === stageIx;
          return (
            <div role="listitem" key={s.key} aria-current={now ? "step" : undefined}>
              <div className="stage-track"><i style={{ width: reached ? "100%" : 0, background: now ? "var(--signal-bright)" : "var(--good-bright)" }} /></div>
              <div className={`stage-label ${now ? "now" : ""}`}>{s.label}</div>
            </div>
          );
        })}
      </div>

      {call.connected && call.sttDown && (
        <div className="room-banner rise-fast" role="alert">
          <AlertTriangle size={16} aria-hidden="true" />
          <span>We can't hear you right now. Type your answer while we try to reconnect.</span>
        </div>
      )}
      {call.connState === "lost" && (
        <div className="room-banner rise-fast" role="alert">
          <AlertTriangle size={16} aria-hidden="true" />
          <span>The call dropped. Reconnect to start a fresh call with the same prep sheet.</span>
          <button type="button" className="btn b-room btn-sm" onClick={() => { call.end(); void call.start(); }}>Reconnect</button>
          <button type="button" className="btn b-room-ghost btn-sm" onClick={call.end}>Dismiss</button>
        </div>
      )}

      <div className="room-body">
        <RoomStage
          connState={call.connState}
          roleTitle={plan ? plan.role_title : null}
          stage={call.stageInfo.stage}
          topic={call.stageInfo.topic}
          questionIndex={call.stageInfo.questionIndex}
          totalQuestions={totalQuestions}
          aiState={call.aiState}
          stillListening={call.stillListening}
          micLevel={call.micLevel}
          muted={call.muted}
          aiCaption={lastAi?.text ?? ""}
          turns={call.turns}
          partialCaption={call.partialCaption}
          startedAt={call.startedAt}
          hasPlan={Boolean(plan)}
          micError={call.micError}
          devText={devText}
          onDevText={setDevText}
          onSend={send}
          onStart={() => void call.start()}
          onEnd={() => setConfirmEnd(true)}
          onToggleMute={call.toggleMute}
          onDone={call.finishTurn}
          hasDebrief={Boolean(call.scorecard)}
        />
        {!plan && (
          <p className="room-note">
            No prep sheet, so the questions are general. <Link to="/prepare">Add your resume</Link> for questions about your own work.
          </p>
        )}
      </div>

      {call.scorecard && (
        <section id="debrief" className="debrief-band" aria-label="Debrief">
          <div className="container" style={{ paddingTop: 64, paddingBottom: 96 }}>
            <p className="kicker sig" style={{ marginBottom: 14 }}>03 · Review</p>
            <p className="hint" role="status" style={{ marginBottom: 28, fontSize: 14 }}>
              {user ? (call.saved ? <>Saved. See it any time on your <Link to="/dashboard">dashboard</Link>.</> : "Saving to your dashboard…") : "Guest interviews are not saved. Sign in before your next one to keep your scores."}
            </p>
            <Debrief
              scorecard={call.scorecard}
              meta={`${formatDate(Date.now() / 1000).toUpperCase()} · ${call.scorecard.turns_evaluated} ANSWERS`}
              calls={call.llmCalls}
              actions={
                <>
                  <Link className="btn b-ink" to="/prepare">Drill the weak spots</Link>
                  {user && <Link className="btn b-line" to="/dashboard">Open notebook</Link>}
                </>
              }
            />
          </div>
        </section>
      )}

      {coachOpen && (
        <Drawer title="Live coach" subtitle="Only you see this. The interviewer gets the whispers." onClose={() => setCoachOpen(false)}>
          {graded === 0 ? (
            <div className="empty-dashed" style={{ padding: "32px 20px", fontSize: 14 }}>Scores appear after your first answer.</div>
          ) : (
            [...call.evaluations].reverse().map((ev, i) => <Scores key={`${ev.turn_id}-${i}`} ev={ev} />)
          )}
          <OutageToggle />
        </Drawer>
      )}

      {confirmEnd && (
        <ConfirmDialog
          title="End the interview now?"
          body={graded ? `You've answered ${graded} graded question${graded > 1 ? "s" : ""}. ${user ? "They're saved as a partial interview." : "Guest answers are not saved."}` : "Nothing has been graded yet, so there won't be a score for this call."}
          confirmLabel="End call"
          cancelLabel="Keep going"
          onCancel={() => setConfirmEnd(false)}
          onConfirm={() => {
            setConfirmEnd(false);
            call.end();
          }}
        />
      )}

      {blocker.state === "blocked" && (
        <ConfirmDialog
          title="Leave the interview?"
          body={`Leaving ends the call. ${
            !user ? "Guest answers are not saved." : call.saved ? "Your interview and debrief are already saved." : "Answers graded so far are saved as a partial interview."
          }`}
          confirmLabel="End call and leave"
          cancelLabel="Stay"
          onCancel={() => blocker.reset()}
          onConfirm={() => {
            call.end();
            blocker.proceed();
          }}
        />
      )}
    </div>
  );
}
