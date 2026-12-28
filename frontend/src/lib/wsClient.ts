import type {
  FinalScorecard,
  InterviewStageKey,
  LLMCallTelemetry,
  MemoryAuditEntry,
  TurnEvaluation,
} from "./interviewApi";

export type ServerEvent =
  | { type: "session.ready"; session_id: string; sample_rate: number }
  | { type: "vad.status"; speaking: boolean }
  | { type: "stt.partial"; turn_id: number; text: string }
  | { type: "stt.final"; turn_id: number; text: string }
  | { type: "stt.reopened"; turn_id: number }
  | { type: "stt.status"; available: boolean }
  | { type: "stt.waiting"; waiting: boolean }
  | { type: "ai.text_delta"; turn_id: number; text: string }
  | {
      type: "audio.chunk";
      turn_id: number;
      seq: number;
      sample_rate: number;
      pcm_b64: string;
    }
  | { type: "audio.clear"; turn_id: number; reason: string }
  | { type: "audio.pause"; turn_id: number }
  | { type: "audio.resume"; turn_id: number }
  | {
      type: "metrics.turn";
      turn_id: number;
      stt_ms: number;
      llm_ttft_ms: number;
      tts_ttfa_ms: number;
      ttfa_ms: number;
      /** TTFA plus the end-of-turn silence; missing on older servers. */
      perceived_ms?: number | null;
    }
  | {
      type: "stage.changed";
      stage: InterviewStageKey;
      topic: string;
      question_index: number;
      total_questions: number;
      reason: string;
    }
  | {
      type: "scorer.turn_evaluated";
      evaluation: TurnEvaluation;
    }
  | {
      type: "interview.scorecard";
      scorecard: FinalScorecard;
    }
  | {
      type: "telemetry.llm_call";
      record: LLMCallTelemetry;
    }
  | {
      type: "memory.updated";
      entries: MemoryAuditEntry[];
    };

export type ConnState = "disconnected" | "connecting" | "connected" | "error" | "lost";

export class InterviewWSClient {
  private ws: WebSocket | null = null;

  constructor(
    private readonly url: string,
    private readonly onEvent: (ev: ServerEvent) => void,
    /** "lost" means the socket closed without the user ending the call. */
    private readonly onStateChange: (state: ConnState) => void
  ) {}

  connect(): void {
    if (this.ws) return;
    this.onStateChange("connecting");
    const socket = new WebSocket(this.url);
    socket.binaryType = "arraybuffer";

    socket.onopen = () => {
      this.onStateChange("connected");
      socket.send(JSON.stringify({ type: "client.start_session" }));
    };

    socket.onmessage = (msg) => {
      if (typeof msg.data === "string") {
        try {
          const parsed = JSON.parse(msg.data) as ServerEvent;
          this.onEvent(parsed);
        } catch {
          // Ignore malformed control frames
        }
      }
    };

    socket.onerror = () => {
      this.onStateChange("error");
    };

    socket.onclose = () => {
      if (this.ws !== socket) return; // closed on purpose via disconnect()
      this.ws = null;
      this.onStateChange("lost");
    };

    this.ws = socket;
  }

  sendAudioChunk(pcm: Int16Array): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(pcm.buffer);
    }
  }

  sendMute(muted: boolean): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "client.mute", muted }));
    }
  }

  sendFinishTurn(): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "client.finish_turn" }));
    }
  }

  sendPlaybackMark(turnId: number, seq: number): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "client.playback_mark", turn_id: turnId, seq }));
    }
  }

  sendTextInput(text: string): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "client.text_input", text }));
    }
  }

  disconnect(): void {
    if (!this.ws) return;
    if (this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "client.stop_session" }));
    }
    this.ws.close();
    this.ws = null;
    this.onStateChange("disconnected");
  }
}
