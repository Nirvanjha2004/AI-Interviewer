import React, { useEffect, useRef, useState } from "react";
import { MicAudioCapture } from "./lib/audioCapture";
import { StreamingAudioPlayer } from "./lib/audioPlayer";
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

const WS_URL =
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

      default:
        break;
    }
  };

  const startCall = async () => {
    setMicError(null);
    playerRef.current = new StreamingAudioPlayer();
    const client = new InterviewWSClient(WS_URL, handleServerEvent, setConnState);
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
        "Microphone permission unavailable — you can still test the live WebSocket & TTS loop using the quick-test bar below."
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
          <h1>Voice Mock Interviewer — Phase 1</h1>
          <p>Live WebSocket Voice Loop · VAD · Streaming STT/TTS · Barge-In</p>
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
                : "Ready to connect"}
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
              {connState === "connecting" ? "Connecting..." : "Start Call"}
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
            Click <strong>Start Call</strong> and speak into your microphone. Try
            interrupting the AI mid-sentence to test instant Barge-In!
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
          placeholder="Optional quick-test: type an answer while connected to hear streaming TTS..."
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
    </main>
  );
}
