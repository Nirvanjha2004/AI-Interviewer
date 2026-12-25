"""Phase 1 follow-up #1: the AI counts as speaking until the browser finishes PLAYING,
not until the server finishes sending. See docs/improvements/phase-1-voice-followups.md."""

from __future__ import annotations

import asyncio
from typing import AsyncIterator

import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.voice.llm_base import MockStreamingLLM
from app.voice.session import VoiceSession
from app.voice.stt_base import MockStreamingSTT
from app.voice.tts_base import MockStreamingTTS, StreamingTTS
from app.voice.vad import VoiceActivityDetector

LOUD = (np.ones(320) * 8000).astype(np.int16).tobytes()
FIRST = "Got it, that sounds like a solid project."
SECOND = "What was the hardest technical bottleneck you ran into?"


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class OneSecondTTS(StreamingTTS):
    """Returns one second of audio per clause instantly, like a fast cloud TTS."""

    async def stream_audio(self, text: str) -> AsyncIterator[bytes]:
        for _ in range(10):
            yield bytes(3200)  # 100ms at 16kHz, 16-bit


class GreetingLLM(MockStreamingLLM):
    def build_opening_greeting(self) -> str:
        return "Hi Alex, thanks for joining. Could you introduce yourself?"


def make_session(tts: StreamingTTS | None = None, llm=None):
    events: list[dict] = []
    clock = FakeClock()

    async def emit(event: dict) -> None:
        events.append(event)

    session = VoiceSession(
        emit=emit,
        vad=VoiceActivityDetector(),
        stt=MockStreamingSTT(),
        llm=llm or MockStreamingLLM(token_delay_s=0),
        tts=tts or OneSecondTTS(),
        clock=clock,
    )
    return session, events, clock


async def speak(session: VoiceSession, chunks: int = 10) -> None:
    for _ in range(chunks):
        await session.handle_audio_chunk(LOUD)


def clears(events: list[dict]) -> list[dict]:
    return [e for e in events if e["type"] == "audio.clear"]


def assistant_lines(session: VoiceSession) -> list[str]:
    return [m["content"] for m in session.history if m["role"] == "assistant"]


async def reply_fully_sent(session: VoiceSession) -> None:
    """The mock reply has two clauses, so two seconds of audio are queued in the browser."""
    await session.handle_text_input("My answer.")
    await session.wait_idle()


async def test_interrupt_after_everything_was_sent_but_still_playing_clears_audio():
    session, events, clock = make_session()
    await reply_fully_sent(session)
    clock.now += 0.5
    assert session.is_ai_speaking is True

    await speak(session)

    assert [(e["turn_id"], e["reason"]) for e in clears(events)] == [(1, "barge_in")]
    assert session.is_ai_speaking is False


async def test_speaking_after_playback_ended_is_a_normal_turn():
    session, events, clock = make_session()
    await reply_fully_sent(session)
    clock.now += 2.1
    assert session.is_ai_speaking is False

    await speak(session)

    assert clears(events) == []
    assert assistant_lines(session) == [f"{FIRST} {SECOND}"]


async def test_playback_marks_correct_the_estimate_when_the_browser_is_behind():
    session, events, clock = make_session()
    await reply_fully_sent(session)
    clock.now += 1.9
    session.handle_playback_mark(turn_id=1, seq=10)  # only the first second was played
    clock.now += 0.5  # past the original estimate, one second of audio was still left
    assert session.is_ai_speaking is True
    clock.now += 0.6
    assert session.is_ai_speaking is False


async def test_bogus_marks_do_not_break_the_playback_clock():
    session, _, _ = make_session()
    await reply_fully_sent(session)
    session.handle_playback_mark(turn_id=99, seq=5)
    session.handle_playback_mark(turn_id=1, seq=-7)
    assert session.is_ai_speaking is True
    session.handle_playback_mark(turn_id=1, seq=10_000)
    assert session.is_ai_speaking is False


async def test_late_interrupt_trims_the_saved_reply_to_what_was_heard():
    session, _, clock = make_session()
    await reply_fully_sent(session)
    clock.now += 1.2
    session.handle_playback_mark(turn_id=1, seq=12)

    await speak(session)

    assert assistant_lines(session) == [FIRST]
    assert session._last_question_asked == FIRST


async def test_late_interrupt_before_a_full_sentence_removes_the_saved_reply():
    session, _, clock = make_session()
    await reply_fully_sent(session)
    clock.now += 0.3
    session.handle_playback_mark(turn_id=1, seq=3)

    await speak(session)

    assert assistant_lines(session) == []
    assert session._last_question_asked == ""


async def test_typed_input_during_playback_clears_the_old_reply():
    session, events, clock = make_session()
    await reply_fully_sent(session)
    clock.now += 0.5

    await session.handle_text_input("Next answer.")

    assert [(e["turn_id"], e["reason"]) for e in clears(events)] == [(1, "new_input")]
    await session.close()


async def test_greeting_does_not_block_and_can_be_interrupted():
    session, events, _ = make_session(
        tts=MockStreamingTTS(chunk_delay_s=0.01), llm=GreetingLLM(token_delay_s=0)
    )
    await session.start_opening_greeting()
    assert session.history == []  # returned before the greeting was spoken
    while not any(e["type"] == "audio.chunk" for e in events):
        await asyncio.sleep(0.005)

    await speak(session)

    assert [(e["turn_id"], e["reason"]) for e in clears(events)] == [(0, "barge_in")]
    sent = len([e for e in events if e["type"] == "audio.chunk"])
    await asyncio.sleep(0.05)
    assert len([e for e in events if e["type"] == "audio.chunk"]) == sent
    await session.close()


async def test_uninterrupted_greeting_is_saved_in_history():
    session, events, _ = make_session(llm=GreetingLLM(token_delay_s=0))
    await session.start_opening_greeting()
    await session.wait_idle()
    greeting = GreetingLLM().build_opening_greeting()
    assert assistant_lines(session) == [greeting]
    assert session._last_question_asked == greeting
    assert not [e for e in events if e["type"] == "metrics.turn"]


def test_greeting_can_be_interrupted_over_the_real_websocket():
    client = TestClient(app)
    plan = client.post(
        "/api/sessions/prepare",
        data={"jd_text": "Backend engineer. Python, Postgres.", "resume_text": "Alex\nPython engineer"},
    ).json()
    with client.websocket_connect(f"/ws/interview?plan_id={plan['plan_id']}") as ws:
        while ws.receive_json()["type"] != "audio.chunk":
            pass
        for _ in range(10):
            ws.send_bytes(LOUD)
        for _ in range(400):
            ev = ws.receive_json()
            if ev["type"] in {"audio.clear", "vad.status"}:
                break
        assert ev == {"type": "audio.clear", "turn_id": 0, "reason": "barge_in"}
