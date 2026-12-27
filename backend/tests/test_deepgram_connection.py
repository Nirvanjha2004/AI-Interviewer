"""Phase 1 follow-up #6: the Deepgram connection survives silence, and a drop does not end the call.
Uses a local fake Deepgram server over a real WebSocket."""

from __future__ import annotations

import asyncio
import contextlib
import json

import numpy as np
import pytest
import websockets

from app.voice.llm_base import MockStreamingLLM
from app.voice.session import VoiceSession
from app.voice.stt_base import DeepgramStreamingSTT
from app.voice.tts_base import MockStreamingTTS
from app.voice.vad import VoiceActivityDetector


def chunk(n: int) -> bytes:
    return np.full(320, 8000 + n, dtype=np.int16).tobytes()


class FakeDeepgram:
    """Closes a connection that stays idle, and answers Finalize with what it heard."""

    def __init__(self, idle_s: float = 10.0) -> None:
        self.idle_s = idle_s
        self.finalize_delay_s = 0.0
        self.ignores_finalize = False
        self.audio: list[list[bytes]] = []  # per connection
        self.texts: list[dict] = []
        self.sockets: list = []
        self.server = None
        self.port = 0

    async def start(self) -> None:
        self.server = await websockets.serve(self._handle, "127.0.0.1", self.port)
        self.port = self.server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        self.server.close()
        await self.server.wait_closed()

    @property
    def url(self) -> str:
        return f"ws://127.0.0.1:{self.port}"

    async def _handle(self, ws) -> None:
        heard: list[bytes] = []
        self.audio.append(heard)
        self.sockets.append(ws)
        with contextlib.suppress(websockets.ConnectionClosed):
            while True:
                try:
                    msg = await asyncio.wait_for(ws.recv(), self.idle_s)
                except asyncio.TimeoutError:
                    await ws.close(1011, "NET-0001")
                    return
                if isinstance(msg, bytes):
                    heard.append(msg)
                    continue
                self.texts.append(json.loads(msg))
                if self.texts[-1]["type"] == "Finalize" and not self.ignores_finalize:
                    await asyncio.sleep(self.finalize_delay_s)
                    await self.say(f"heard {len(heard)} chunks", 0, len(heard), from_finalize=True)

    async def say(self, text: str, first: int, count: int, **extra) -> None:
        """A final result that covers `count` 20ms chunks from chunk `first` of the connection."""
        await self.sockets[-1].send(json.dumps({
            "channel": {"alternatives": [{"transcript": text}]},
            "is_final": True, "start": first * 0.02, "duration": count * 0.02, **extra,
        }))


@pytest.fixture
async def deepgram():
    server = FakeDeepgram()
    await server.start()
    yield server
    await server.stop()


def make_stt(server: FakeDeepgram, **kwargs) -> DeepgramStreamingSTT:
    return DeepgramStreamingSTT(api_key="fake", base_url=server.url, **kwargs)


async def test_keepalive_holds_the_line_through_a_long_silence(deepgram):
    deepgram.idle_s = 0.3
    stt = make_stt(deepgram, keepalive_s=0.05)
    stt.start_turn()
    await stt.feed_audio(chunk(1))
    await asyncio.sleep(0.8)
    await stt.feed_audio(chunk(2))
    await asyncio.sleep(0.05)
    assert deepgram.audio == [[chunk(1), chunk(2)]]  # still the first connection
    assert {"type": "KeepAlive"} in deepgram.texts
    await stt.close()


async def test_no_keepalive_while_audio_is_flowing(deepgram):
    stt = make_stt(deepgram, keepalive_s=0.2)
    stt.start_turn()
    for i in range(20):
        await stt.feed_audio(chunk(i))
        await asyncio.sleep(0.02)
    assert deepgram.texts == []
    await stt.close()


async def test_a_drop_mid_sentence_reconnects_and_loses_no_audio(deepgram):
    stt = make_stt(deepgram)
    stt.start_turn()
    for i in range(5):
        await stt.feed_audio(chunk(i))
    await asyncio.sleep(0.05)
    await deepgram.sockets[0].close(1011)
    for i in range(5, 8):
        await stt.feed_audio(chunk(i))
    assert await stt.finalize() == "heard 8 chunks"
    assert deepgram.audio[1] == [chunk(i) for i in range(8)]
    await stt.close()


async def test_words_already_confirmed_are_kept_and_not_sent_twice(deepgram):
    stt = make_stt(deepgram)
    stt.start_turn()
    for i in range(5):
        await stt.feed_audio(chunk(i))
    await deepgram.say("I used Redis", 0, 3)
    await asyncio.sleep(0.05)
    await deepgram.sockets[0].close(1011)
    await stt.feed_audio(chunk(5))
    assert await stt.finalize() == "I used Redis heard 3 chunks"
    assert deepgram.audio[1] == [chunk(3), chunk(4), chunk(5)]
    await stt.close()


async def test_a_drop_just_before_the_turn_ends_still_gives_the_transcript(deepgram):
    stt = make_stt(deepgram)
    stt.start_turn()
    for i in range(5):
        await stt.feed_audio(chunk(i))
    await asyncio.sleep(0.05)
    await deepgram.sockets[0].close(1011)
    assert await stt.finalize() == "heard 5 chunks"
    await stt.close()


async def test_audio_of_a_finished_turn_is_not_sent_again(deepgram):
    stt = make_stt(deepgram)
    stt.start_turn()
    await stt.feed_audio(chunk(1))
    await stt.finalize()
    await deepgram.sockets[0].close(1011)
    stt.start_turn()
    await stt.feed_audio(chunk(2))
    await asyncio.sleep(0.05)
    assert deepgram.audio[1] == [chunk(2)]
    await stt.close()


async def test_call_survives_an_outage_tells_the_user_and_recovers(deepgram):
    events: list[dict] = []

    async def emit(event: dict) -> None:
        events.append(event)

    def status() -> list[bool]:
        return [e["available"] for e in events if e["type"] == "stt.status"]

    session = VoiceSession(
        emit=emit, vad=VoiceActivityDetector(), stt=make_stt(deepgram, retry_after_s=0.05),
        llm=MockStreamingLLM(token_delay_s=0), tts=MockStreamingTTS(chunk_delay_s=0),
    )
    for i in range(12):
        await session.handle_audio_chunk(chunk(i))
    assert status() == []

    await deepgram.sockets[0].close(1011)
    await deepgram.stop()
    for i in range(12, 15):
        await session.handle_audio_chunk(chunk(i))
    assert status() == [False]  # told once, and nothing was raised

    await deepgram.start()
    await asyncio.sleep(0.1)
    await session.handle_audio_chunk(chunk(15))
    assert status() == [False, True]
    for _ in range(30):
        await session.handle_audio_chunk(bytes(640))
    final = next(e for e in events if e["type"] == "stt.final")
    assert final["text"] == f"heard {16 + 29} chunks"  # nothing from the outage was lost
    await session.close()


async def test_retries_are_spaced_out_during_an_outage(deepgram):
    stt = make_stt(deepgram, retry_after_s=60)
    await deepgram.stop()
    attempts = 0
    connect = stt._connect

    async def counting():
        nonlocal attempts
        attempts += 1
        await connect()

    stt._connect = counting
    stt.start_turn()
    for i in range(10):
        assert await stt.feed_audio(chunk(i)) is None
    assert attempts == 1
    assert stt.available is False
    assert await stt.finalize() == ""
    await stt.close()
    await deepgram.start()


async def test_waits_for_the_last_words_of_the_answer(deepgram):
    """Seen with the real service: the final transcript takes longer than 80ms."""
    deepgram.finalize_delay_s = 0.4
    stt = make_stt(deepgram)
    stt.start_turn()
    await stt.feed_audio(chunk(1))
    assert await stt.finalize() == "heard 1 chunks"
    await stt.close()


async def test_does_not_wait_when_everything_is_already_transcribed(deepgram):
    deepgram.finalize_delay_s = 5
    stt = make_stt(deepgram)
    stt.start_turn()
    await stt.feed_audio(chunk(1))
    await deepgram.say("Yes.", 0, 1)
    await asyncio.sleep(0.05)
    assert await asyncio.wait_for(stt.finalize(), 0.5) == "Yes."
    await stt.close()


async def test_a_very_late_transcript_does_not_leak_into_the_next_answer(deepgram):
    stt = make_stt(deepgram)
    stt.FINALIZE_WAIT_S = 0.1
    deepgram.finalize_delay_s = 0.3
    stt.start_turn()
    await stt.feed_audio(chunk(1))
    assert await stt.finalize() == ""  # gave up waiting
    stt.start_turn()
    await stt.feed_audio(chunk(2))
    await asyncio.sleep(0.4)
    assert await stt.feed_audio(chunk(3)) is None
    await stt.close()


async def test_asks_again_when_the_final_transcript_covers_only_part_of_the_audio(deepgram):
    """Seen with the real service: Finalize only covers the audio processed so far."""
    parts = [("I used Redis for caching in", 0, 40), ("our payment service.", 40, 45)]

    async def say_next_part(*_args, **_kwargs) -> None:
        await say(*parts.pop(0), from_finalize=True)

    say, deepgram.say = deepgram.say, say_next_part
    stt = make_stt(deepgram)
    stt.start_turn()
    for i in range(100):  # the last 15 chunks are silence nobody transcribes
        await stt.feed_audio(chunk(i))
    text = await asyncio.wait_for(stt.finalize(), 1.5)
    assert text == "I used Redis for caching in our payment service."
    await stt.close()


async def test_words_heard_so_far_are_kept_when_the_final_transcript_never_comes(deepgram):
    stt = make_stt(deepgram)
    stt.FINALIZE_WAIT_S = 0.1
    deepgram.finalize_delay_s = 5
    stt.start_turn()
    await stt.feed_audio(chunk(1))
    await deepgram.say("I used Redis", 0, 1)
    await stt.feed_audio(chunk(2))
    await deepgram.say("for caching", 1, 1, is_final=False)
    await asyncio.sleep(0.05)
    assert await stt.finalize() == "I used Redis for caching"
    await stt.close()


async def test_finalize_is_not_sent_while_the_last_word_is_still_being_transcribed(deepgram):
    """Seen with the real service: an early Finalize cut "service" out of the answer."""
    stt = make_stt(deepgram)
    stt.start_turn()
    for i in range(60):
        await stt.feed_audio(chunk(i))

    async def deepgram_notices_the_pause() -> None:
        await asyncio.sleep(0.2)
        await deepgram.say("in our payment service.", 0, 35)  # the rest is silence

    task = asyncio.create_task(deepgram_notices_the_pause())
    assert await asyncio.wait_for(stt.finalize(), 0.4) == "in our payment service."
    assert {"type": "Finalize"} not in deepgram.texts
    await task
    await stt.close()


async def test_a_five_second_stall_does_not_lose_half_the_answer(deepgram):
    """Seen with the real service: 8 of 32 answers ended at "I used Redis for"."""
    stt = make_stt(deepgram)
    deepgram.ignores_finalize = True  # a stalled service does not answer this either
    stt.start_turn()
    for i in range(100):
        await stt.feed_audio(chunk(i))
    await deepgram.say("I used Redis for", 0, 50, is_final=False)
    await asyncio.sleep(0.05)

    async def recover() -> None:
        await asyncio.sleep(4.8)
        await deepgram.say("I used Redis for caching.", 0, 75)

    task = asyncio.create_task(recover())
    started = asyncio.get_running_loop().time()
    assert await stt.finalize() == "I used Redis for caching."
    assert asyncio.get_running_loop().time() - started < 5.3  # not the full 6 seconds
    await task
    await stt.close()


async def test_a_line_that_keeps_dropping_cannot_double_the_wait(deepgram):
    stt = make_stt(deepgram)
    stt.FINALIZE_WAIT_S = 1.0
    stt.start_turn()
    await stt.feed_audio(chunk(1))
    deepgram.ignores_finalize = True

    async def drop() -> None:
        await asyncio.sleep(0.8)
        await deepgram.sockets[0].close(1011)

    task = asyncio.create_task(drop())
    started = asyncio.get_running_loop().time()
    await stt.finalize()
    assert asyncio.get_running_loop().time() - started < 1.3
    await task
    await stt.close()


async def test_a_drop_during_the_wait_is_noticed_and_the_answer_is_recovered(deepgram):
    stt = make_stt(deepgram)
    stt.start_turn()
    for i in range(5):
        await stt.feed_audio(chunk(i))
    deepgram.ignores_finalize = True

    async def drop() -> None:
        await asyncio.sleep(0.2)
        deepgram.ignores_finalize = False
        await deepgram.sockets[0].close(1011)

    task = asyncio.create_task(drop())
    assert await asyncio.wait_for(stt.finalize(), 2) == "heard 5 chunks"
    assert len(deepgram.audio) == 2
    await task
    await stt.close()
