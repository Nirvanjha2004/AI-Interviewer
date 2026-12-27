export function float32ToInt16Pcm(floatSamples: Float32Array): Int16Array {
  const out = new Int16Array(floatSamples.length);
  for (let i = 0; i < floatSamples.length; i++) {
    const clamped = Math.max(-1, Math.min(1, floatSamples[i]));
    out[i] = clamped < 0 ? Math.round(clamped * 32768) : Math.round(clamped * 32767);
  }
  return out;
}

export function base64ToInt16(b64: string): Int16Array {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) {
    bytes[i] = bin.charCodeAt(i);
  }
  const usable = bytes.byteLength - (bytes.byteLength % 2);
  return new Int16Array(bytes.buffer, bytes.byteOffset, usable / 2);
}

/**
 * Pure barge-in turn tracker (unit-tested in Node + used by Web Audio player).
 * Drops any late-arriving audio chunk belonging to a cancelled turn_id.
 */
export class PcmTurnQueue {
  private readonly cancelledTurns = new Set<number>();

  constructor(private readonly onStopNow: () => void) {}

  shouldAcceptChunk(turnId: number): boolean {
    return !this.cancelledTurns.has(turnId);
  }

  clearTurn(turnId: number): void {
    this.cancelledTurns.add(turnId);
    this.onStopNow();
  }

  reset(): void {
    this.cancelledTurns.clear();
    this.onStopNow();
  }
}

/**
 * Batch 4: throttles "I finished playing chunk N" marks so the server can trim the
 * interviewer's history to what the candidate actually heard when they interrupt.
 */
export class PlaybackMarker {
  private lastTurn = -1;
  private lastSeq = -1;
  private lastSentAt = -Infinity;

  constructor(private readonly intervalMs = 100) {}

  played(turnId: number, seq: number, nowMs: number): { turnId: number; seq: number } | null {
    if (turnId === this.lastTurn && seq <= this.lastSeq) return null;
    const newTurn = turnId !== this.lastTurn;
    this.lastTurn = turnId;
    this.lastSeq = seq;
    if (!newTurn && nowMs - this.lastSentAt < this.intervalMs) return null;
    this.lastSentAt = nowMs;
    return { turnId, seq };
  }
}

export type PlayedListener = (turnId: number, seq: number) => void;

/**
 * Gapless Web Audio PCM player with <10ms instant stop on barge-in.
 */
export class StreamingAudioPlayer {
  private ctx: AudioContext | null = null;
  private nextPlayTime = 0;
  private pausedTurn: number | null = null;
  private activeSources: AudioBufferSourceNode[] = [];
  private readonly turnQueue: PcmTurnQueue;
  private readonly stopped = new WeakSet<AudioBufferSourceNode>();

  /** onPlayed fires when a chunk finishes playing naturally (not when cut off by barge-in). */
  constructor(private readonly onPlayed?: PlayedListener) {
    this.turnQueue = new PcmTurnQueue(() => this.stopAllScheduled());
  }

  private ensureContext(): AudioContext {
    if (!this.ctx) {
      this.ctx = new AudioContext();
    }
    if (this.pausedTurn !== null) {
      void this.ctx.suspend();
    } else if (this.ctx.state === "suspended") {
      void this.ctx.resume();
    }
    return this.ctx;
  }

  enqueueChunk(turnId: number, pcmB64: string, sampleRate: number, seq?: number): void {
    if (!this.turnQueue.shouldAcceptChunk(turnId)) {
      return;
    }

    const ctx = this.ensureContext();
    const int16 = base64ToInt16(pcmB64);
    if (int16.length === 0) return;

    const float32 = new Float32Array(int16.length);
    for (let i = 0; i < int16.length; i++) {
      float32[i] = int16[i] / 32768;
    }

    const audioBuffer = ctx.createBuffer(1, float32.length, sampleRate);
    audioBuffer.copyToChannel(float32, 0);

    const source = ctx.createBufferSource();
    source.buffer = audioBuffer;
    source.connect(ctx.destination);

    const now = ctx.currentTime;
    const startAt = Math.max(now + 0.01, this.nextPlayTime);
    source.start(startAt);
    this.nextPlayTime = startAt + audioBuffer.duration;

    this.activeSources.push(source);
    source.onended = () => {
      this.activeSources = this.activeSources.filter((s) => s !== source);
      if (seq !== undefined && !this.stopped.has(source)) this.onPlayed?.(turnId, seq);
    };
  }

  clearTurn(turnId: number): void {
    this.turnQueue.clearTurn(turnId);
    this.resumeTurn(turnId);
  }

  /** Hold the audio without losing any of it: the server is deciding if this is an interruption. */
  pauseTurn(turnId: number): void {
    if (!this.turnQueue.shouldAcceptChunk(turnId)) return;
    this.pausedTurn = turnId;
    void this.ctx?.suspend();
  }

  resumeTurn(turnId: number): void {
    if (this.pausedTurn !== turnId) return;
    this.pausedTurn = null;
    void this.ctx?.resume();
  }

  stopAllScheduled(): void {
    for (const src of this.activeSources) {
      this.stopped.add(src);
      try {
        src.stop();
        src.disconnect();
      } catch {
        // Ignore already-stopped nodes
      }
    }
    this.activeSources = [];
    this.nextPlayTime = this.ctx ? this.ctx.currentTime : 0;
  }

  dispose(): void {
    this.turnQueue.reset();
    void this.ctx?.close();
    this.ctx = null;
  }
}
