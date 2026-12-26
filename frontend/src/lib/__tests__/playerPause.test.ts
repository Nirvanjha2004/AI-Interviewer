import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { StreamingAudioPlayer } from "../audioPlayer";

class FakeContext {
  static last: FakeContext;
  state = "running";
  currentTime = 0;
  destination = {};
  started = 0;
  stopped = 0;
  constructor() {
    FakeContext.last = this;
  }
  async suspend() {
    this.state = "suspended";
  }
  async resume() {
    this.state = "running";
  }
  async close() {}
  createBuffer(_c: number, length: number, rate: number) {
    return { duration: length / rate, copyToChannel() {} };
  }
  createBufferSource() {
    return {
      connect() {},
      disconnect() {},
      start: () => (this.started += 1),
      stop: () => (this.stopped += 1),
    };
  }
}

const CHUNK = btoa("\x01\x00".repeat(320));

describe("StreamingAudioPlayer pause/resume (the server is deciding if it was a real interruption)", () => {
  beforeEach(() => vi.stubGlobal("AudioContext", FakeContext));
  afterEach(() => vi.unstubAllGlobals());

  it("keeps queued and newly arriving chunks while paused, then continues", () => {
    const player = new StreamingAudioPlayer();
    player.enqueueChunk(1, CHUNK, 16000, 1);
    player.pauseTurn(1);
    expect(FakeContext.last.state).toBe("suspended");

    player.enqueueChunk(1, CHUNK, 16000, 2);
    expect(FakeContext.last.state).toBe("suspended");
    expect(FakeContext.last.started).toBe(2);
    expect(FakeContext.last.stopped).toBe(0);

    player.resumeTurn(1);
    expect(FakeContext.last.state).toBe("running");
  });

  it("clearing while paused drops the audio and lets the next turn play", () => {
    const player = new StreamingAudioPlayer();
    player.enqueueChunk(1, CHUNK, 16000, 1);
    player.pauseTurn(1);
    player.clearTurn(1);
    expect(FakeContext.last.stopped).toBe(1);
    player.enqueueChunk(2, CHUNK, 16000, 1);
    expect(FakeContext.last.state).toBe("running");
  });

  it("a pause before the first chunk holds it back", () => {
    const player = new StreamingAudioPlayer();
    player.pauseTurn(1);
    player.enqueueChunk(1, CHUNK, 16000, 1);
    expect(FakeContext.last.state).toBe("suspended");
  });

  it("ignores a pause for a turn that was already cleared", () => {
    const player = new StreamingAudioPlayer();
    player.enqueueChunk(1, CHUNK, 16000, 1);
    player.clearTurn(1);
    player.pauseTurn(1);
    player.enqueueChunk(2, CHUNK, 16000, 1);
    expect(FakeContext.last.state).toBe("running");
  });
});
