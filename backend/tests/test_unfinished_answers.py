"""Phase 1 follow-up #11: a pause to think in the middle of a sentence does not end the turn."""

from __future__ import annotations

import asyncio
import contextlib

import numpy as np
import pytest

from app.voice.llm_base import MockStreamingLLM
from app.voice.session import VoiceSession
from app.voice.stt_base import StreamingSTT
from app.voice.tts_base import MockStreamingTTS
from app.voice.turn_end import looks_unfinished
from app.voice.vad import VoiceActivityDetector

LOUD = np.full(320, 8000, dtype=np.int16).tobytes()
QUIET = bytes(640)


@pytest.mark.parametrize(
    "text",
    ["I used Redis for", "I used Redis for.", "We chose Kafka because", "It was slow, and", "I think the",
     "We moved it to our...", "So, um", "I used Redis,", "I used Redis...", "I moved that"],
)
def test_text_that_stops_mid_sentence_looks_unfinished(text):
    assert looks_unfinished(text) is True


@pytest.mark.parametrize(
    "text",
    ["", "Yes.", "I used Redis for caching.", "I used Redis", "What is that for?", "We scaled Postgres.", "I did that."],
)
def test_other_text_does_not(text):
    assert looks_unfinished(text) is False


class ScriptedSTT(StreamingSTT):
    hears_real_words = True

    def __init__(self, texts: list[str]) -> None:
        self.texts = texts

    def start_turn(self) -> None: ...

    async def feed_audio(self, pcm_bytes: bytes):
        return self.texts[0] if self.texts else None

    async def finalize(self) -> str:
        return self.texts.pop(0)


def make_session(*texts: str, wait_ms: int = 1000) -> tuple[VoiceSession, list[dict]]:
    events: list[dict] = []

    async def emit(event: dict) -> None:
        events.append(event)

    session = VoiceSession(
        emit=emit, vad=VoiceActivityDetector(), stt=ScriptedSTT(list(texts)),
        llm=MockStreamingLLM(token_delay_s=0), tts=MockStreamingTTS(chunk_delay_s=0),
        unfinished_wait_ms=wait_ms,
    )
    return session, events


async def speak(session: VoiceSession, quiet_chunks: int = 30) -> None:
    for frame in [LOUD] * 20 + [QUIET] * quiet_chunks:
        await session.handle_audio_chunk(frame)


def answers(session: VoiceSession) -> list[str]:
    return [m["content"] for m in session.history if m["role"] == "user"]


async def test_the_rest_of_the_sentence_joins_the_same_answer():
    session, events = make_session("I used Redis for", "caching.")
    await speak(session)
    await asyncio.sleep(0.1)
    assert answers(session) == []  # the AI has not started
    await speak(session)
    assert answers(session) == ["I used Redis for caching."]
    finals = [(e["turn_id"], e["text"]) for e in events if e["type"] == "stt.final"]
    assert finals == [(1, "I used Redis for caching.")]
    await asyncio.sleep(0.6)
    assert len(answers(session)) == 1  # the timer does not send it again
    await session.close()


async def test_the_caption_keeps_the_first_half():
    session, events = make_session("I used Redis for", "caching.")
    await speak(session)
    assert [e for e in events if e["type"] == "stt.partial"][-1]["text"] == "I used Redis for"
    await speak(session)
    assert [e for e in events if e["type"] == "stt.partial"][-1]["text"] == "I used Redis for caching."
    await session.close()


async def test_an_unfinished_answer_is_sent_when_nothing_follows():
    session, _ = make_session("I used Redis for", wait_ms=1000)  # 600ms are already over
    await speak(session)
    await asyncio.sleep(0.2)
    assert answers(session) == []
    await asyncio.sleep(0.4)
    assert answers(session) == ["I used Redis for"]
    await session.close()


async def test_a_finished_sentence_is_answered_at_once():
    session, _ = make_session("I used Redis for caching.")
    await speak(session)
    assert answers(session) == ["I used Redis for caching."]
    await session.close()


async def test_a_noise_during_the_wait_does_not_lose_the_first_half():
    session, _ = make_session("I used Redis for", "")
    await speak(session)
    await speak(session)
    assert answers(session) == ["I used Redis for"]
    await session.close()


async def test_muting_while_carrying_on_still_sends_the_first_half():
    session, _ = make_session("I used Redis for", "caching.")
    await speak(session)
    await speak(session, quiet_chunks=0)
    session.set_muted(True)
    await asyncio.sleep(0.6)
    assert answers(session) == ["I used Redis for"]
    await session.close()


async def test_voice_that_just_started_is_not_talked_over():
    session, _ = make_session("I used Redis for", "caching.")
    await speak(session)
    await asyncio.sleep(0.3)
    for _ in range(5):  # 100ms: too short for the VAD to be sure
        await session.handle_audio_chunk(LOUD)
    await asyncio.sleep(0.2)
    assert answers(session) == []
    await speak(session)
    assert answers(session) == ["I used Redis for caching."]
    await session.close()


async def test_a_typed_answer_is_added_to_the_first_half():
    session, _ = make_session("I used Redis for")
    await speak(session)
    await session.handle_text_input("caching")
    await asyncio.sleep(0.5)
    assert answers(session) == ["I used Redis for caching"]
    await session.close()


async def test_a_call_that_ends_during_the_wait_sends_nothing_more():
    session, events = make_session("I used Redis for")
    await speak(session)
    await session.close()
    count = len(events)
    await asyncio.sleep(0.5)
    assert len(events) == count


async def test_wait_is_measured_from_when_the_user_stopped():
    """A slow transcript uses up the wait; it does not add to it."""
    session, _ = make_session("I used Redis for", wait_ms=1500)
    finalize = session.stt.finalize

    async def slow() -> str:
        await asyncio.sleep(0.4)
        return await finalize()

    session.stt.finalize = slow
    await speak(session)  # 0.6s of silence and 0.4s of transcribing are over
    await asyncio.sleep(0.35)
    assert answers(session) == []
    await asyncio.sleep(0.35)
    assert answers(session) == ["I used Redis for"]
    with contextlib.suppress(Exception):
        await session.close()
