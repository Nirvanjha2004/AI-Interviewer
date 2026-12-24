import React, { useEffect, useRef, useState } from "react";
import { GatewayTelemetryBar } from "./components/GatewayTelemetryBar";
import { LiveScoreDrawer } from "./components/LiveScoreDrawer";
import { MemoryProfilePanel } from "./components/MemoryProfilePanel";
import { SetupForm } from "./components/SetupForm";
import { StageProgressBar } from "./components/StageProgressBar";
import { MicAudioCapture } from "./lib/audioCapture";
import { StreamingAudioPlayer } from "./lib/audioPlayer";
import {
  buildInterviewWsUrl,
  DEFAULT_USER_ID,
  FinalScorecard,
  InterviewPlan,
  InterviewStageKey,
  LLMCallTelemetry,
  TurnEvaluation,
} from "./lib/interviewApi";
import { InterviewWSClient, ServerEvent } from "./lib/wsClient";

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
}

const API_BASE_URL =
  import.meta.env.VITE_API_URL ?? "http://localhost:8000";
const WS_BASE_URL =
  import.meta.env.VITE_WS_URL ?? "ws://localhost:8000/ws/interview";

export default function App() {
  const [connState, setConnState] = useState<
    "disconnected" | "connecting" | "connected" | "error"
  >("disconnected");
  const [muted, setMuted] = useState(false);
  const [vadSpeaking, setVadSpeaking] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [partialCaption, setPartialCaption] = useState("");
  const [turns, setTurns] = useState<TranscriptTurn[]>([]);
  const [metrics, setMetrics] = useState<LastMetrics | null>(null);
  const [bargeInCount, setBargeInCount] = useState(0);
  const [devText, setDevText] = useState("");
  const [micError, setMicError] = useState<string | null>(null);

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

  useEffect(() => {
    return () => {
      micRef.current?.stop();
      wsRef.current?.disconnect();
      playerRef.current?.dispose();
    };
  }, []);

  const handleServerEvent = (ev: ServerEvent) => {
    switch (ev.type) {
      case "vad.status":
        setVadSpeaking(ev.speaking);
        if (!ev.speaking) {
          setPartialCaption("");
        }
        break;

      case "stt.partial":
        setPartialCaption(ev.text);
        break;

      case "stt.final":
        setPartialCaption("");
        setTurns((prev) => [
          ...prev,
          { id: `u-${ev.turn_id}`, role: "user", turnId: ev.turn_id, text: ev.text },
        ]);
        break;

      case "ai.text_delta":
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
        playerRef.current?.enqueueChunk(ev.turn_id, ev.pcm_b64, ev.sample_rate);
        break;

      case "audio.clear":
        playerRef.current?.clearTurn(ev.turn_id);
        if (ev.reason === "barge_in") {
          setBargeInCount((c) => c + 1);
        }
        break;

      case "metrics.turn":
        setMetrics({
          turnId: ev.turn_id,
          sttMs: ev.stt_ms,
          llmMs: ev.llm_ttft_ms,
          ttsMs: ev.tts_ttfa_ms,
          ttfaMs: ev.ttfa_ms,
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

    playerRef.current = new StreamingAudioPlayer();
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
    } catch {
      setMicError(
        "Microphone permission unavailable — you can still test the live Multi-Agent Voice Loop using the quick-test bar below."
      );
    }
  };

  const endCall = () => {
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

  return (
    <main className="studio-shell">
      <header className="studio-header">
        <div className="studio-title">
          <h1>Voice Mock Interviewer — Phase 4</h1>
          <p>
            Live Voice Loop · Multi-Agent Brain · LLM Gateway · Long-Term
            Coaching Memory
          </p>
        </div>

        <div className="metrics-strip">
          <span className={`badge ${isConnected ? "live" : ""}`}>
            {connState.toUpperCase()}
          </span>
          <span className="badge fast">
            TTFA:{" "}
            {metrics
              ? `${Math.round(metrics.ttfaMs)}ms (STT ${Math.round(
                  metrics.sttMs
                )} · LLM ${Math.round(metrics.llmMs)} · TTS ${Math.round(
                  metrics.ttsMs
                )})`
              : "—"}
          </span>
          {bargeInCount > 0 && (
            <span className="badge barge">Barge-Ins: {bargeInCount}</span>
          )}
        </div>
      </header>

      <SetupForm
        apiBaseUrl={API_BASE_URL}
        plan={plan}
        disabled={isConnected}
        onPlanReady={setPlan}
      />

      <GatewayTelemetryBar apiBaseUrl={API_BASE_URL} calls={llmCalls} />

      {plan && (
        <StageProgressBar
          stage={stageInfo.stage}
          topic={stageInfo.topic}
          questionIndex={stageInfo.questionIndex}
          totalQuestions={
            stageInfo.totalQuestions || plan.core_questions.length
          }
        />
      )}

      <section className="control-card">
        <div className="mic-status">
          <div className={`vad-orb ${vadSpeaking ? "speaking" : ""}`}>
            {vadSpeaking ? "LIVE" : "IDLE"}
          </div>
          <div>
            <strong>
              {vadSpeaking
                ? "Server VAD hears your voice"
                : isConnected
                ? "Listening for speech..."
                : plan
                ? `Prep Sheet ready for ${plan.role_title}`
                : "Generate a Prep Sheet above (or start a freeform voice test)"}
            </strong>
            <div className="meter-track" aria-label="Microphone volume meter">
              <div
                className="meter-fill"
                style={{ width: `${Math.round(micLevel * 100)}%` }}
              />
            </div>
          </div>
        </div>

        <div className="btn-group">
          {!isConnected ? (
            <button
              className="btn-primary"
              onClick={startCall}
              disabled={connState === "connecting"}
            >
              {connState === "connecting"
                ? "Connecting..."
                : plan
                ? "Start Grounded Interview"
                : "Start Freeform Call"}
            </button>
          ) : (
            <>
              <button className="btn-secondary" onClick={toggleMute}>
                {muted ? "Unmute Mic" : "Mute Mic"}
              </button>
              <button className="btn-danger" onClick={endCall}>
                End Call
              </button>
            </>
          )}
        </div>
      </section>

      {micError && (
        <p style={{ color: "#b45309", fontSize: "0.88rem" }}>{micError}</p>
      )}

      <section className="transcript-card" aria-label="Live conversation transcript">
        {turns.length === 0 && !partialCaption && (
          <p style={{ color: "#64748b", fontSize: "0.92rem" }}>
            Load a sample Resume & JD (or upload your own), click{" "}
            <strong>Generate Interview Prep Sheet</strong>, then start the call
            to experience the 4-stage mock interview with background scoring.
          </p>
        )}

        {turns.map((turn) => (
          <div key={turn.id} className={`turn-bubble ${turn.role}`}>
            <div className="turn-meta">
              {turn.role === "user" ? "You" : "AI Interviewer"} · Turn #{turn.turnId}
            </div>
            <div>{turn.text}</div>
          </div>
        ))}

        {partialCaption && (
          <div className="turn-bubble partial">
            <div className="turn-meta">Live Captions (Speaking...)</div>
            <div>{partialCaption}</div>
          </div>
        )}
      </section>

      <form className="dev-input-row" onSubmit={sendQuickText}>
        <input
          type="text"
          placeholder="Optional quick-test: type an answer while connected (try a vague 5-word answer to trigger Follow-Up!)..."
          value={devText}
          onChange={(e) => setDevText(e.target.value)}
          disabled={!isConnected}
        />
        <button
          type="submit"
          className="btn-secondary"
          disabled={!isConnected || !devText.trim()}
        >
          Send Turn
        </button>
      </form>

      {plan?.coaching_note && (
        <p className="memory-note" role="note">
          Returning-candidate coaching note: {plan.coaching_note}
        </p>
      )}

      {(plan || evaluations.length > 0 || scorecard) && (
        <LiveScoreDrawer evaluations={evaluations} scorecard={scorecard} />
      )}

      <MemoryProfilePanel
        apiBaseUrl={API_BASE_URL}
        userId={DEFAULT_USER_ID}
        refreshKey={memoryRefreshKey}
      />
    </main>
  );
}
