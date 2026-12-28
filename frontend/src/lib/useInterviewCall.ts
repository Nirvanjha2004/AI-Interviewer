import { useCallback, useEffect, useRef, useState } from "react";
import type { AiState } from "../components/RoomStage";
import { MicAudioCapture } from "./audioCapture";
import { PlaybackMarker, StreamingAudioPlayer } from "./audioPlayer";
import {
  buildInterviewWsUrl,
  FinalScorecard,
  InterviewPlan,
  InterviewStageKey,
  LLMCallTelemetry,
  TurnEvaluation,
} from "./interviewApi";
import { describeMicError } from "./status";
import { ConnState, InterviewWSClient, ServerEvent } from "./wsClient";

export interface TranscriptTurn {
  id: string;
  role: "user" | "ai";
  turnId: number;
  text: string;
}

export interface LastMetrics {
  turnId: number;
  sttMs: number;
  llmMs: number;
  ttsMs: number;
  ttfaMs: number;
  perceivedMs: number | null;
}

export interface StageInfo {
  stage: InterviewStageKey;
  topic: string;
  questionIndex: number;
  totalQuestions: number;
}

const FIRST_STAGE: StageInfo = { stage: "intro", topic: "Introduction", questionIndex: 0, totalQuestions: 0 };

/** Everything one live call needs: socket, mic, speaker and what the server tells us. */
export function useInterviewCall(wsBaseUrl: string, plan: InterviewPlan | null) {
  const [connState, setConnState] = useState<ConnState>("disconnected");
  const [muted, setMuted] = useState(false);
  const [aiState, setAiState] = useState<AiState>("idle");
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [vadSpeaking, setVadSpeaking] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [partialCaption, setPartialCaption] = useState("");
  const [turns, setTurns] = useState<TranscriptTurn[]>([]);
  const [metrics, setMetrics] = useState<LastMetrics | null>(null);
  const [bargeInCount, setBargeInCount] = useState(0);
  const [micError, setMicError] = useState<string | null>(null);
  const [sttDown, setSttDown] = useState(false);
  const [stillListening, setStillListening] = useState(false);
  const [stageInfo, setStageInfo] = useState<StageInfo>(FIRST_STAGE);
  const [evaluations, setEvaluations] = useState<TurnEvaluation[]>([]);
  const [scorecard, setScorecard] = useState<FinalScorecard | null>(null);
  const [llmCalls, setLlmCalls] = useState<LLMCallTelemetry[]>([]);
  /** True once the server saved this interview to the account (history and notebook). */
  const [saved, setSaved] = useState(false);

  const speakingTimer = useRef<number | null>(null);
  const wsRef = useRef<InterviewWSClient | null>(null);
  const micRef = useRef<MicAudioCapture | null>(null);
  const playerRef = useRef<StreamingAudioPlayer | null>(null);

  // The orb shows what the AI is doing. Speaking falls back to idle shortly after the last audio/text.
  const markSpeaking = () => {
    setAiState("speaking");
    if (speakingTimer.current) window.clearTimeout(speakingTimer.current);
    speakingTimer.current = window.setTimeout(() => setAiState("idle"), 900);
  };

  // Leaving the page hangs up: nothing keeps the mic or the socket open in the background.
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
        setTurns((prev) => [...prev, { id: `u-${ev.turn_id}`, role: "user", turnId: ev.turn_id, text: ev.text }]);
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
          if (prev.some((t) => t.id === aiId)) {
            return prev.map((t) => (t.id === aiId ? { ...t, text: t.text + ev.text } : t));
          }
          return [...prev, { id: aiId, role: "ai", turnId: ev.turn_id, text: ev.text }];
        });
        break;

      case "audio.chunk":
        markSpeaking();
        playerRef.current?.enqueueChunk(ev.turn_id, ev.pcm_b64, ev.sample_rate, ev.seq);
        break;

      case "audio.clear":
        playerRef.current?.clearTurn(ev.turn_id);
        if (ev.reason === "barge_in") setBargeInCount((c) => c + 1);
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
        setSaved(true);
        break;

      default:
        break;
    }
  };

  const start = async () => {
    setMicError(null);
    setTurns([]);
    setEvaluations([]);
    setScorecard(null);
    setLlmCalls([]);
    setBargeInCount(0);
    setMetrics(null);
    setSttDown(false);
    setStillListening(false);
    setSaved(false);
    setStageInfo(FIRST_STAGE);
    setStartedAt(Date.now());
    setAiState("idle");

    const marker = new PlaybackMarker(100);
    playerRef.current = new StreamingAudioPlayer((turnId, seq) => {
      const mark = marker.played(turnId, seq, performance.now());
      if (mark) wsRef.current?.sendPlaybackMark(mark.turnId, mark.seq);
    });
    const client = new InterviewWSClient(
      buildInterviewWsUrl(wsBaseUrl, plan ? plan.plan_id : null),
      handleServerEvent,
      setConnState
    );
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

  const end = () => {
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

  const sendText = (text: string) => {
    if (!text.trim() || connState !== "connected") return false;
    wsRef.current?.sendTextInput(text.trim());
    return true;
  };

  const finishTurn = useCallback(() => wsRef.current?.sendFinishTurn(), []);

  return {
    connState,
    connected: connState === "connected",
    muted,
    aiState: vadSpeaking ? ("listening" as const) : aiState,
    startedAt,
    micLevel,
    partialCaption,
    turns,
    metrics,
    bargeInCount,
    micError,
    sttDown,
    stillListening,
    stageInfo,
    evaluations,
    scorecard,
    llmCalls,
    saved,
    start,
    end,
    toggleMute,
    sendText,
    finishTurn,
  };
}

export type InterviewCall = ReturnType<typeof useInterviewCall>;
