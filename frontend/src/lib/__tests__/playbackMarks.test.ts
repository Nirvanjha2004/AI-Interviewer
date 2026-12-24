import { afterEach, describe, expect, it, vi } from "vitest";
import { PlaybackMarker } from "../audioPlayer";
import { InterviewWSClient } from "../wsClient";

describe("PlaybackMarker (tells the server what the candidate actually heard)", () => {
  it("sends the first played chunk, then at most one mark per interval", () => {
    const m = new PlaybackMarker(100);
    expect(m.played(1, 1, 0)).toEqual({ turnId: 1, seq: 1 });
    expect(m.played(1, 2, 20)).toBeNull();
    expect(m.played(1, 3, 40)).toBeNull();
    expect(m.played(1, 4, 120)).toEqual({ turnId: 1, seq: 4 });
  });

  it("sends immediately when a new turn starts playing", () => {
    const m = new PlaybackMarker(100);
    m.played(1, 5, 0);
    expect(m.played(2, 1, 10)).toEqual({ turnId: 2, seq: 1 });
  });

  it("never goes backwards", () => {
    const m = new PlaybackMarker(0);
    m.played(1, 9, 0);
    expect(m.played(1, 3, 500)).toBeNull();
  });
});

describe("websocket playback mark message", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("sends client.playback_mark with turn and seq", () => {
    const sent: string[] = [];
    class Sock {
      readyState = 1;
      binaryType = "";
      onopen?: () => void;
      constructor() {
        setTimeout(() => this.onopen?.());
      }
      send(d: string) {
        sent.push(d);
      }
      close() {}
    }
    vi.stubGlobal("WebSocket", Object.assign(Sock, { OPEN: 1 }));
    const c = new InterviewWSClient("ws://x", () => undefined, () => undefined);
    c.connect();
    c.sendPlaybackMark(3, 41);
    expect(JSON.parse(sent.at(-1)!)).toEqual({ type: "client.playback_mark", turn_id: 3, seq: 41 });
  });
});
