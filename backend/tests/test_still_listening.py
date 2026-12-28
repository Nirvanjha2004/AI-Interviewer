"""Phase 1 follow-up #10: tell the user when the transcript of their answer is late."""

from __future__ import annotations

import asyncio

import numpy as np

from app.voice import session as session_module
from app.voice.llm_base import MockStreamingLLM
from app.voice.session import VoiceSession
from app.voice.stt_base import StreamingSTT
from app.voice.tts_base import MockStreamingTTS
from app.voice.vad import VoiceActivityDetector

LOUD = np.full(320, 8000, dtype=np.int16).tobytes()
QUIET = bytes(640)


class SlowSTT(StreamingSTT):
    hears_real_words = True

    def __init__(self, delay_s: float, texts: list[str]) -> None:
        self.delay_s, self.texts = delay_s, texts
        self.cancelled = False

    def start_turn(self) -> None: ...

    async def feed_audio(self, pcm_bytes: bytes):
        return None

    async def finalize(self) -> str:
        try:
            await asyncio.sleep(self.delay_s)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        return self.texts.pop(0)


def make_session(stt: SlowSTT, monkeypatch) -> tuple[VoiceSession, list[dict]]:
    monkeypatch.setattr(session_module, "STILL_LISTENING_AFTER_S", 0.05)
    events: list[dict] = []

    async def emit(event: dict) -> None:
        events.append(event)

    session = VoiceSession(
        emit=emit, vad=VoiceActivityDetector(), stt=stt,
        llm=MockStreamingLLM(token_delay_s=0), tts=MockStreamingTTS(chunk_delay_s=0),
    )
    return session, events


async def speak(session: VoiceSession) -> None:
    for frame in [LOUD] * 20 + [QUIET] * 30:
        await session.handle_audio_chunk(frame)


def names(events: list[dict]) -> list:
    return [e["waiting"] if e["type"] == "stt.waiting" else e["type"]
            for e in events if e["type"] in ("stt.waiting", "stt.final")]


async def test_a_late_transcript_shows_still_listening_until_it_arrives(monkeypatch):
    session, events = make_session(SlowSTT(0.2, ["I used Redis."]), monkeypatch)
    await speak(session)
    assert names(events) == [True, False, "stt.final"]
    await session.close()


async def test_a_normal_answer_shows_nothing(monkeypatch):
    session, events = make_session(SlowSTT(0, ["I used Redis."]), monkeypatch)
    await speak(session)
    assert names(events) == ["stt.final"]
    await session.close()


async def test_the_message_goes_away_even_if_no_words_came(monkeypatch):
    session, events = make_session(SlowSTT(0.2, [""]), monkeypatch)
    await speak(session)
    assert names(events) == [True, False]
    await session.close()


async def test_speech_during_the_wait_is_not_lost(monkeypatch):
    """The browser keeps sending audio. It waits in line and continues the same answer."""
    session, events = make_session(SlowSTT(0.2, ["I used Redis.", "Wait, I meant Postgres."]), monkeypatch)
    await speak(session)
    await speak(session)
    finals = [e["text"] for e in events if e["type"] == "stt.final"]
    assert finals == ["I used Redis.", "I used Redis. Wait, I meant Postgres."]
    await session.close()


async def test_a_call_that_ends_during_the_wait_leaves_nothing_running(monkeypatch):
    stt = SlowSTT(60, ["never"])
    session, _ = make_session(stt, monkeypatch)
    call = asyncio.create_task(speak(session))
    await asyncio.sleep(0.15)
    call.cancel()
    await asyncio.gather(call, return_exceptions=True)
    await asyncio.sleep(0)
    assert stt.cancelled is True
    await session.close()
