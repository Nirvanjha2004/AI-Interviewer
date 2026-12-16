import { describe, expect, it } from "vitest";
import {
  base64ToInt16,
  float32ToInt16Pcm,
  PcmTurnQueue,
} from "../audioPlayer";

describe("audioPlayer PCM utilities & Barge-In turn queue", () => {
  it("converts Float32 browser mic samples into clipped 16-bit PCM bytes", () => {
    const pcm = float32ToInt16Pcm(new Float32Array([0.0, 0.5, -0.5, 1.5, -1.5]));
    expect(pcm[0]).toBe(0);
    expect(pcm[1]).toBeGreaterThan(16000);
    expect(pcm[2]).toBeLessThan(-16000);
    expect(pcm[3]).toBe(32767);
    expect(pcm[4]).toBe(-32768);
  });

  it("decodes base64 PCM chunks back into Int16 samples", () => {
    // 2 samples: 0x0100 (256 little-endian) and 0x0000 (0)
    const b64 = btoa(String.fromCharCode(0x00, 0x01, 0x00, 0x00));
    const decoded = base64ToInt16(b64);
    expect(decoded.length).toBe(2);
    expect(decoded[0]).toBe(256);
    expect(decoded[1]).toBe(0);
  });

  it("drops stale audio chunks for cancelled turns and invokes instant stop on clearTurn", () => {
    let stopCalls = 0;
    const queue = new PcmTurnQueue(() => {
      stopCalls += 1;
    });

    // Turn 1 chunks accepted before cancellation
    expect(queue.shouldAcceptChunk(1)).toBe(true);

    // Barge-in cancels Turn 1 immediately
    queue.clearTurn(1);
    expect(stopCalls).toBe(1);

    // Any late-arriving packet from Turn 1 over Wi-Fi MUST be dropped!
    expect(queue.shouldAcceptChunk(1)).toBe(false);

    // Turn 2 chunks are accepted cleanly
    expect(queue.shouldAcceptChunk(2)).toBe(true);
  });
});
