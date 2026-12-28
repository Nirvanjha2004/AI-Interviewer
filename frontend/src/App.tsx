import React, { useEffect, useRef, useState } from "react";
import { GatewayTelemetryBar } from "./components/GatewayTelemetryBar";
import { CoachPanel, ReportCard } from "./components/LiveScoreDrawer";
import { MemoryProfilePanel } from "./components/MemoryProfilePanel";
import { CallbackMark } from "./components/CallbackMark";
import { AuthDialog } from "./components/AuthDialog";
import { AuthUser, fetchMe, logout, tokenStore } from "./lib/auth";
import { AiState, RoomStage } from "./components/RoomStage";
import { SetupForm } from "./components/SetupForm";
import { StageProgressBar } from "./components/StageProgressBar";
import { MicAudioCapture } from "./lib/audioCapture";
import { PlaybackMarker, StreamingAudioPlayer } from "./lib/audioPlayer";
import {
  buildInterviewWsUrl,
  FinalScorecard,
  InterviewPlan,
  InterviewStageKey,
  LLMCallTelemetry,
  TurnEvaluation,
} from "./lib/interviewApi";
import { ConnState, InterviewWSClient, ServerEvent } from "./lib/wsClient";
import { checkBackend, describeMicError, describeResponseTime } from "./lib/status";
import { InterviewHistory } from "./components/InterviewHistory";

interface TranscriptTurn {
  id: string;
  role: "user" | "ai";
  turnId: number;
  text: string;
}

interface LastMetrics {
  turnId: number;
  sttMs: number;
  llmMs: number;
  ttsMs: number;
  ttfaMs: number;
  perceivedMs: number | null;
}

const API_BASE_URL =
  import.meta.env.VITE_API_URL ?? "http://localhost:8000";
const WS_BASE_URL =
  import.meta.env.VITE_WS_URL ?? "ws://localhost:8000/ws/interview";

export default function App() {
  const [token, setToken] = useState<string | null>(() => tokenStore.get());
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authOpen, setAuthOpen] = useState<null | "login" | "signup">(null);
  const [backendUp, setBackendUp] = useState(true);

  useEffect(() => {
    let alive = true;
    void fetchMe(API_BASE_URL, token).then((me) => {
      if (!alive) return;
      setUser(me);
      if (token && !me) {
        tokenStore.clear(); // expired or revoked
        setToken(null);
      }
    });
    return () => {
      alive = false;
    };
  }, [token]);

  // Error state: poll /health so a stopped backend shows a banner instead of silent failures.
  useEffect(() => {
    let alive = true;
    const probe = async () => {
      const up = await checkBackend(API_BASE_URL);
      if (alive) setBackendUp(up);
    };
    void probe();
    const id = window.setInterval(probe, backendUp ? 15000 : 4000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, [backendUp]);

  const signOut = async () => {
    if (token) await logout(API_BASE_URL, token).catch(() => undefined);
    tokenStore.clear();
    setToken(null);
    setUser(null);
  };

  const [connState, setConnState] = useState<ConnState>("disconnected");
  const [historyKey, setHistoryKey] = useState(0);
  const [muted, setMuted] = useState(false);
  const [aiState, setAiState] = useState<AiState>("idle");
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const speakingTimer = useRef<number | null>(null);
  const [vadSpeaking, setVadSpeaking] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [partialCaption, setPartialCaption] = useState("");
  const [turns, setTurns] = useState<TranscriptTurn[]>([]);
  const [metrics, setMetrics] = useState<LastMetrics | null>(null);
  const [bargeInCount, setBargeInCount] = useState(0);
  const [devText, setDevText] = useState("");
  const [micError, setMicError] = useState<string | null>(null);
  const [sttDown, setSttDown] = useState(false);
  const [stillListening, setStillListening] = useState(false);

  // Phase 2 Multi-Agent Brain state
  const [plan, setPlan] = useState<InterviewPlan | null>(null);
  const [stageInfo, setStageInfo] = useState<{
    stage: InterviewStageKey;
    topic: string;
    questionIndex: number;
    totalQuestions: number;
  }>({
    stage: "intro",
    topic: "Introduction",
    questionIndex: 0,
    totalQuestions: 0,
  });
  const [evaluations, setEvaluations] = useState<TurnEvaluation[]>([]);
  const [scorecard, setScorecard] = useState<FinalScorecard | null>(null);
  const [llmCalls, setLlmCalls] = useState<LLMCallTelemetry[]>([]);
  // Phase 4: bumped when the server reports a notebook update so the panel reloads
  const [memoryRefreshKey, setMemoryRefreshKey] = useState(0);

  const wsRef = useRef<InterviewWSClient | null>(null);
  const micRef = useRef<MicAudioCapture | null>(null);
  const playerRef = useRef<StreamingAudioPlayer | null>(null);

  // The orb shows what the AI is doing. Speaking falls back to idle shortly after the last audio/text.
  const markSpeaking = () => {
    setAiState("speaking");
    if (speakingTimer.current) window.clearTimeout(speakingTimer.current);
    speakingTimer.current = window.setTimeout(() => setAiState("idle"), 900);
  };

  useEffect(() => {
    return () => {
      if (speakingTimer.current) window.clearTimeout(speakingTimer.current);
      micRef.current?.stop();
      wsRef.current?.disconnect();
      playerRef.current?.dispose();
    };
  }, []);

  const handleServerEvent = (ev: ServerEvent) => {
    switch (ev.type) {
      case "vad.status":
        setVadSpeaking(ev.speaking);
        // The caption stays after a pause: only a final transcript or an empty one clears it.
        if (ev.speaking) setAiState("listening");
        break;

      case "stt.reopened":
        // Still the same answer: its line goes back to being live.
        if (speakingTimer.current) window.clearTimeout(speakingTimer.current);
        setAiState("listening");
        setTurns((prev) => prev.filter((t) => t.turnId !== ev.turn_id));
        setEvaluations((prev) => prev.filter((e) => e.turn_id !== ev.turn_id));
        break;

      case "stt.partial":
        setPartialCaption(ev.text);
        break;

      case "stt.final":
        setPartialCaption("");
        setAiState("thinking");
        setTurns((prev) => [
          ...prev,
          { id: `u-${ev.turn_id}`, role: "user", turnId: ev.turn_id, text: ev.text },
        ]);
        break;

      case "stt.status":
        setSttDown(!ev.available);
        break;

      case "stt.waiting":
        setStillListening(ev.waiting);
        break;

      case "ai.text_delta":
        markSpeaking();
        setTurns((prev) => {
          const aiId = `a-${ev.turn_id}`;
          const existing = prev.find((t) => t.id === aiId);
          if (existing) {
            return prev.map((t) =>
              t.id === aiId ? { ...t, text: t.text + ev.text } : t
            );
          }
          return [
            ...prev,
            { id: aiId, role: "ai", turnId: ev.turn_id, text: ev.text },
          ];
        });
        break;

      case "audio.chunk":
        markSpeaking();
        playerRef.current?.enqueueChunk(ev.turn_id, ev.pcm_b64, ev.sample_rate, ev.seq);
        break;

      case "audio.clear":
        playerRef.current?.clearTurn(ev.turn_id);
        if (ev.reason === "barge_in") {
          setBargeInCount((c) => c + 1);
        }
        break;

      case "audio.pause":
        playerRef.current?.pauseTurn(ev.turn_id);
        break;

      case "audio.resume":
        playerRef.current?.resumeTurn(ev.turn_id);
        markSpeaking();
        break;

      case "metrics.turn":
        setMetrics({
          turnId: ev.turn_id,
          sttMs: ev.stt_ms,
          llmMs: ev.llm_ttft_ms,
          ttsMs: ev.tts_ttfa_ms,
          ttfaMs: ev.ttfa_ms,
          perceivedMs: ev.perceived_ms ?? null,
        });
        break;

      case "stage.changed":
        setStageInfo({
          stage: ev.stage,
          topic: ev.topic,
          questionIndex: ev.question_index,
          totalQuestions: ev.total_questions,
        });
        break;

      case "scorer.turn_evaluated":
        setEvaluations((prev) => [...prev, ev.evaluation]);
        break;

      case "interview.scorecard":
        setScorecard(ev.scorecard);
        break;

      case "telemetry.llm_call":
        setLlmCalls((prev) => [...prev, ev.record]);
        break;

      case "memory.updated":
        setMemoryRefreshKey((k) => k + 1);
        setHistoryKey((k) => k + 1);
        break;

      default:
        break;
    }
  };

  const startCall = async () => {
    setMicError(null);
    setTurns([]);
    setEvaluations([]);
    setScorecard(null);
    setLlmCalls([]);
    setBargeInCount(0);
    setMetrics(null);
    setSttDown(false);
    setStillListening(false);
    setStartedAt(Date.now());
    setAiState("idle");

    const marker = new PlaybackMarker(100);
    playerRef.current = new StreamingAudioPlayer((turnId, seq) => {
      const mark = marker.played(turnId, seq, performance.now());
      if (mark) wsRef.current?.sendPlaybackMark(mark.turnId, mark.seq);
    });
    const wsUrl = buildInterviewWsUrl(WS_BASE_URL, plan ? plan.plan_id : null);
    const client = new InterviewWSClient(wsUrl, handleServerEvent, setConnState);
    wsRef.current = client;
    client.connect();

    const mic = new MicAudioCapture();
    micRef.current = mic;
    try {
      await mic.start(
        (pcm) => client.sendAudioChunk(pcm),
        (rms) => setMicLevel(Math.min(1, rms * 5))
      );
    } catch (err) {
      setMicError(describeMicError(err));
    }
  };

  const endCall = () => {
    setConnState("disconnected");
    micRef.current?.stop();
    micRef.current = null;
    wsRef.current?.disconnect();
    wsRef.current = null;
    playerRef.current?.dispose();
    playerRef.current = null;
    setVadSpeaking(false);
    setMicLevel(0);
    setPartialCaption("");
    setMuted(false);
    setAiState("idle");
    setStartedAt(null);
    setSttDown(false);
    setStillListening(false);
  };

  const toggleMute = () => {
    const next = !muted;
    setMuted(next);
    micRef.current?.setMuted(next);
    wsRef.current?.sendMute(next);
  };

  const sendQuickText = (e: React.FormEvent) => {
    e.preventDefault();
    if (!devText.trim() || connState !== "connected") return;
    wsRef.current?.sendTextInput(devText.trim());
    setDevText("");
  };

  const isConnected = connState === "connected";
  const responseTime = describeResponseTime(metrics);

  const lastAi = [...turns].reverse().find((t) => t.role === "ai");
  const scrollTo = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });

  return (
    <div className="site">
      <nav className="nav" aria-label="Main">
        <a className="logo" href="#top">
          <CallbackMark size={34} />
          Callback
        </a>
        <div className="nav-links">
          <a href="#prepare">Prepare</a>
          <a href="#perform">Practice</a>
          <a href="#review">Review</a>
          <a href="#notebook">Notebook</a>
        </div>
        <div className="nav-right">
          <span className={`conn ${isConnected ? "on" : ""}`} title="Connection">
            <span className="dot" />
            {isConnected ? "Live" : connState === "connecting" ? "Connecting" : "Offline"}
          </span>
          <span className="conn" title={responseTime.title}>
            {responseTime.label}
          </span>
          {bargeInCount > 0 && <span className="conn warn">Interrupts {bargeInCount}</span>}
          {user ? (
            <span className="user-chip" title={user.email}>
              {user.email.split("@")[0]}
              <button type="button" className="link-btn" onClick={() => void signOut()}>
                Log out
              </button>
            </span>
          ) : (
            <button type="button" className="btn-line sm" onClick={() => setAuthOpen("login")}>
              Log in
            </button>
          )}
          <button className="btn-ink sm" onClick={() => scrollTo(plan ? "perform" : "prepare")}>
            {plan ? "Go to room" : "Start practice"}
          </button>
        </div>
      </nav>

      {!backendUp && (
        <div className="status-banner" role="alert">
          Can't reach the Callback server at {API_BASE_URL}. Is the backend running?
          <button type="button" className="link-btn" onClick={() => void checkBackend(API_BASE_URL).then(setBackendUp)}>
            Try again
          </button>
        </div>
      )}
      {isConnected && sttDown && (
        <div className="status-banner" role="alert">
          We can't hear you right now. Type your answer while we try to reconnect.
        </div>
      )}
      {connState === "lost" && (
        <div className="status-banner" role="alert">
          The call dropped. Reconnect to start a fresh call with the same prep sheet.
          <button
            type="button"
            className="link-btn"
            onClick={() => {
              endCall();
              void startCall();
            }}
          >
            Reconnect
          </button>
          <button type="button" className="link-btn" onClick={endCall}>
            Dismiss
          </button>
        </div>
      )}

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
          <button className="btn-ink lg" onClick={() => scrollTo("prepare")}>
            Start a mock interview
          </button>
          <button className="btn-line lg" onClick={() => scrollTo("perform")}>
            See the room
          </button>
        </div>
        <ul className="hero-meta">
          <li>Voice, with barge-in</li>
          <li>Live rubric scoring</li>
          <li>Prompt-injection guard</li>
          <li>Private coaching notebook</li>
        </ul>
      </header>

      <section className="section" id="prepare">
        <p className="kicker left">01 · Prepare</p>
        <h2 className="display">Start from your story.</h2>
        <SetupForm
          apiBaseUrl={API_BASE_URL}
          token={token}
          plan={plan}
          disabled={isConnected}
          compact={isConnected}
          onPlanReady={(p) => {
            setPlan(p);
            window.setTimeout(() => scrollTo("perform"), 250);
          }}
        />
        {plan?.coaching_note && (
          <p className="memory-note" role="note">
            <strong>Welcome back.</strong> {plan.coaching_note}
          </p>
        )}
      </section>

      <section className="section" id="perform">
        <p className="kicker left">02 · Perform</p>
        <h2 className="display">A moment of pressure, on demand.</h2>
        <RoomStage
          connState={connState}
          roleTitle={plan ? plan.role_title : null}
          stage={stageInfo.stage}
          topic={stageInfo.topic}
          questionIndex={stageInfo.questionIndex}
          totalQuestions={stageInfo.totalQuestions || plan?.core_questions.length || 0}
          aiState={vadSpeaking ? "listening" : aiState}
          stillListening={stillListening}
          micLevel={micLevel}
          muted={muted}
          aiCaption={lastAi?.text ?? ""}
          turns={turns}
          partialCaption={partialCaption}
          startedAt={startedAt}
          hasPlan={Boolean(plan)}
          micError={micError}
          devText={devText}
          onDevText={setDevText}
          onSend={sendQuickText}
          onStart={startCall}
          onEnd={endCall}
          onToggleMute={toggleMute}
          onDone={() => wsRef.current?.sendFinishTurn()}
        />
      </section>

      <section className="section band" id="review">
        <div className="band-inner">
          <p className="kicker left">03 · Review</p>
          <h2 className="display">Know exactly what to fix.</h2>
          <div className="review-grid">
            <div className="review-main">
              {scorecard ? (
                <ReportCard scorecard={scorecard} />
              ) : (
                <section className="card report placeholder">
                  <p className="kicker left">Your debrief</p>
                  <p className="placeholder-text">
                    Finish an interview and your score, verdict and the three things to work on next
                    land here.
                  </p>
                </section>
              )}
              <CoachPanel evaluations={evaluations} />
            </div>
            <div className="review-side">
              <StageProgressBar
                stage={stageInfo.stage}
                topic={stageInfo.topic}
                questionIndex={stageInfo.questionIndex}
                totalQuestions={stageInfo.totalQuestions || plan?.core_questions.length || 0}
              />
              <InterviewHistory apiBaseUrl={API_BASE_URL} token={user ? token : null} refreshKey={historyKey} />
              <div id="notebook">
                <MemoryProfilePanel
                  apiBaseUrl={API_BASE_URL}
                  token={user ? token : null}
                  onLoginClick={() => setAuthOpen("signup")}
                  refreshKey={memoryRefreshKey}
                />
              </div>
              <GatewayTelemetryBar apiBaseUrl={API_BASE_URL} calls={llmCalls} />
            </div>
          </div>
        </div>
      </section>

      {authOpen && (
        <AuthDialog
          apiBaseUrl={API_BASE_URL}
          initialMode={authOpen}
          onClose={() => setAuthOpen(null)}
          onAuthed={(session) => {
            tokenStore.set(session.token);
            setToken(session.token);
            setUser(session.user);
            setAuthOpen(null);
          }}
        />
      )}

      <footer className="footer">
        <span className="logo">
          <CallbackMark size={24} />
          Callback
        </span>
        <span>Practice locally. Your notebook stays yours.</span>
      </footer>
    </div>
  );
}
