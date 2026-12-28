import { FormEvent, useEffect, useState } from "react";
import { Link, useBlocker, useLocation, useParams } from "react-router";
import { GatewayTelemetryBar } from "../components/GatewayTelemetryBar";
import { CoachPanel, ReportCard } from "../components/LiveScoreDrawer";
import { RoomStage } from "../components/RoomStage";
import { StageProgressBar } from "../components/StageProgressBar";
import { WS_BASE_URL } from "../lib/config";
import { fetchInterviewPlan, InterviewPlan } from "../lib/interviewApi";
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
      <section className="section page">
        <p className="muted-note" role="status">Loading your prep sheet…</p>
      </section>
    );
  }
  if (load.status === "error") {
    return (
      <section className="section page">
        <p className="kicker left">02 · Perform</p>
        <h1 className="display">This room is closed.</h1>
        <p className="muted-note" role="alert">{load.message}</p>
        <div className="page-actions">
          <Link className="btn-ink" to="/prepare">Make a new prep sheet</Link>
        </div>
      </section>
    );
  }
  // key: a different plan gets a fresh call, never the old one's transcript.
  return <InterviewRoom key={load.plan?.plan_id ?? "freeform"} plan={load.plan} />;
}

function InterviewRoom({ plan }: { plan: InterviewPlan | null }) {
  const { apiBaseUrl, user } = useSession();
  const call = useInterviewCall(WS_BASE_URL, plan);
  const [devText, setDevText] = useState("");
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
  const hasDebrief = Boolean(call.scorecard) || call.evaluations.length > 0;

  return (
    <>
      <section className="section page">
        <div className="page-head">
          <div>
            <p className="kicker left">02 · Perform</p>
            <h1 className="display">{plan ? plan.role_title : "Freeform practice"}</h1>
          </div>
          <div className="page-chips">
            <span className={`conn ${call.connected ? "on" : ""}`} title="Connection">
              <span className="dot" />
              {call.connected ? "Live" : call.connState === "connecting" ? "Connecting" : "Offline"}
            </span>
            <span className="conn" title={responseTime.title}>{responseTime.label}</span>
            {call.bargeInCount > 0 && <span className="conn warn">Interrupts {call.bargeInCount}</span>}
          </div>
        </div>

        {call.connected && call.sttDown && (
          <div className="status-banner" role="alert">
            We can't hear you right now. Type your answer while we try to reconnect.
          </div>
        )}
        {call.connState === "lost" && (
          <div className="status-banner" role="alert">
            The call dropped. Reconnect to start a fresh call with the same prep sheet.
            <button
              type="button"
              className="link-btn"
              onClick={() => {
                call.end();
                void call.start();
              }}
            >
              Reconnect
            </button>
            <button type="button" className="link-btn" onClick={call.end}>
              Dismiss
            </button>
          </div>
        )}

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
          onEnd={call.end}
          onToggleMute={call.toggleMute}
          onDone={call.finishTurn}
        />
        {!plan && (
          <p className="muted-note page-note">
            No prep sheet, so the questions are general. <Link to="/prepare">Add your resume</Link> for questions
            about your own work.
          </p>
        )}
      </section>

      {hasDebrief && (
        <section className="section band" aria-label="Debrief">
          <div className="band-inner">
            <p className="kicker left">03 · Review</p>
            <h2 className="display">Know exactly what to fix.</h2>
            {call.scorecard && (
              <p className="muted-note page-note" role="status">
                {user ? (
                  call.saved ? (
                    <>Saved. See it any time on your <Link to="/dashboard">dashboard</Link>.</>
                  ) : (
                    "Saving to your dashboard…"
                  )
                ) : (
                  "Guest interviews are not saved. Log in before your next one to keep your scores."
                )}
              </p>
            )}
            <div className="review-grid">
              <div className="review-main">
                {call.scorecard && <ReportCard scorecard={call.scorecard} />}
                <CoachPanel evaluations={call.evaluations} />
              </div>
              <div className="review-side">
                <StageProgressBar
                  stage={call.stageInfo.stage}
                  topic={call.stageInfo.topic}
                  questionIndex={call.stageInfo.questionIndex}
                  totalQuestions={totalQuestions}
                />
                <GatewayTelemetryBar apiBaseUrl={apiBaseUrl} calls={call.llmCalls} />
              </div>
            </div>
          </div>
        </section>
      )}

      {blocker.state === "blocked" && (
        <div className="modal-backdrop">
          <div className="modal" role="alertdialog" aria-modal="true" aria-labelledby="leave-title">
            <h2 id="leave-title">Leave the interview?</h2>
            <p className="muted-note">
              Leaving ends the call. {user ? "Answers graded so far are saved as a partial interview." : "Guest answers are not saved."}
            </p>
            <div className="page-actions">
              <button type="button" className="btn-line" onClick={() => blocker.reset()}>
                Stay
              </button>
              <button
                type="button"
                className="btn-danger"
                onClick={() => {
                  call.end();
                  blocker.proceed();
                }}
              >
                End call and leave
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
