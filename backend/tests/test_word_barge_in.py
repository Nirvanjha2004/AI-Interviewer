"""Phase 1 follow-up #4: voice pauses the AI, words decide whether it stops.
See docs/improvements/phase-1-voice-followups.md."""

from __future__ import annotations

import asyncio
from typing import AsyncIterator

import numpy as np
import pytest

from app.voice.interruption import is_interruption
from app.voice.llm_base import MockStreamingLLM
from app.voice.playback import ReplyPlayback
from app.voice.session import VoiceSession
from app.voice.stt_base import DeepgramStreamingSTT, MockStreamingSTT, StreamingSTT
from app.voice.tts_base import StreamingTTS
from app.voice.vad import VoiceActivityDetector

LOUD = np.full(320, 8000, dtype=np.int16).tobytes()
QUIET = bytes(640)


@pytest.mark.parametrize(
    "text",
    ["", "Yeah.", "okay", "Mm-hmm", "uh-huh", "Yeah, okay.", "Got it.", "I see", "right right",
     "That makes sense", "um", "Redis"],
)
def test_nods_and_single_words_do_not_interrupt(text):
    assert is_interruption(text) is False


@pytest.mark.parametrize(
    "text",
    ["Wait", "stop!", "No.", "Actually", "Sorry?", "yeah wait", "I meant Postgres",
     "Yeah, I know that", "used Redis"],
)
def test_stop_words_and_real_sentences_interrupt(text):
    assert is_interruption(text) is True


def test_only_real_transcribers_are_trusted_to_decide():
    """The mock invents words for any sound, so it must keep the loudness-only rule."""
    assert MockStreamingSTT().hears_real_words is False
    assert DeepgramStreamingSTT(api_key="x").hears_real_words is True


def test_playback_clock_stands_still_while_paused():
    reply = ReplyPlayback(turn_id=1)
    reply.add_chunk(0, 2.0, now=10.0)
    reply.pause(now=11.0)
    assert reply.is_playing(now=99.0) is True
    reply.add_chunk(0, 1.0, now=50.0)  # still generating while paused
    reply.resume(now=100.0)
    assert reply.remaining(now=100.0) == pytest.approx(2.0)
    assert reply.is_playing(now=102.1) is False


class ScriptedSTT(StreamingSTT):
    """Real-word transcriber: the test sets what has been heard so far."""

    hears_real_words = True

    def __init__(self) -> None:
        self.heard = ""

    def start_turn(self) -> None:
        self.heard = ""

    async def feed_audio(self, pcm_bytes: bytes):
        return self.heard or None

    async def finalize(self) -> str:
        text, self.heard = self.heard, ""
        return text


class InstantTTS(StreamingTTS):
    async def stream_audio(self, text: str) -> AsyncIterator[bytes]:
        for _ in range(10):
            yield bytes(3200)  # one second of audio per clause


class SilentLLM(MockStreamingLLM):
    """Still thinking: never produces a word."""

    async def stream_reply(self, history):
        await asyncio.sleep(30)
        yield ""


class Call:
    def __init__(self, decision_ms: int = 60_000, llm=None) -> None:
        self.now = 100.0
        self.events: list[dict] = []
        self.stt = ScriptedSTT()

        async def emit(event: dict) -> None:
            self.events.append(event)

        self.session = VoiceSession(
            emit=emit, vad=VoiceActivityDetector(), stt=self.stt,
            llm=llm or MockStreamingLLM(token_delay_s=0), tts=InstantTTS(),
            clock=lambda: self.now, interrupt_decision_ms=decision_ms,
        )

    async def ai_is_talking(self) -> None:
        """Two seconds of audio are queued in the browser, half a second was played."""
        await self.session.handle_text_input("My answer.")
        await self.session.wait_idle()
        self.now += 0.5
        self.events.clear()

    async def voice(self, words: str = "") -> None:
        for _ in range(10):
            await self.session.handle_audio_chunk(LOUD)
        await self.hears(words)

    async def hears(self, words: str) -> None:
        self.stt.heard = words
        await self.session.handle_audio_chunk(LOUD)

    async def goes_quiet(self) -> None:
        for _ in range(30):
            await self.session.handle_audio_chunk(QUIET)

    def audio_control(self) -> list[tuple]:
        return [
            (e["type"], e["turn_id"]) for e in self.events
            if e["type"] in {"audio.pause", "audio.resume", "audio.clear"}
        ]

    def user_lines(self) -> list[str]:
        return [m["content"] for m in self.session.history if m["role"] == "user"]


async def test_yeah_pauses_then_resumes_and_is_not_an_answer():
    call = Call()
    await call.ai_is_talking()
    await call.voice("Yeah.")
    assert call.audio_control() == [("audio.pause", 1)]

    await call.goes_quiet()

    assert call.audio_control() == [("audio.pause", 1), ("audio.resume", 1)]
    assert call.user_lines() == ["My answer."]
    assert not [e for e in call.events if e["type"] == "stt.final"]
    assert call.session.is_ai_speaking is True


async def test_noise_without_words_resumes():
    call = Call()
    await call.ai_is_talking()
    await call.voice("")
    await call.goes_quiet()
    assert call.audio_control() == [("audio.pause", 1), ("audio.resume", 1)]
    assert call.user_lines() == ["My answer."]


async def test_wait_stops_the_ai_and_becomes_the_next_turn():
    call = Call()
    await call.ai_is_talking()
    await call.voice("Wait")
    assert call.audio_control() == [("audio.pause", 1), ("audio.clear", 1)]
    assert call.session.is_ai_speaking is False

    await call.hears("Wait, I meant Postgres.")
    await call.goes_quiet()

    assert call.user_lines() == ["My answer.", "Wait, I meant Postgres."]
    final = next(e for e in call.events if e["type"] == "stt.final")
    assert final["turn_id"] == 2
    await call.session.close()


async def test_words_that_only_arrive_in_the_final_transcript_still_interrupt():
    call = Call()
    await call.ai_is_talking()
    await call.voice("")
    call.stt.finalize = lambda: asyncio.sleep(0, "I meant Postgres.")
    await call.goes_quiet()
    assert call.audio_control() == [("audio.pause", 1), ("audio.clear", 1)]
    assert call.user_lines() == ["My answer.", "I meant Postgres."]
    await call.session.close()


async def test_constant_noise_does_not_keep_the_ai_paused_and_late_words_still_stop_it():
    call = Call(decision_ms=20)
    await call.ai_is_talking()
    await call.voice("")
    await asyncio.sleep(0.06)  # no more mic audio needed: the timer resumes by itself
    assert call.audio_control() == [("audio.pause", 1), ("audio.resume", 1)]

    await call.hears("sorry I have a question")

    assert call.audio_control()[-1] == ("audio.clear", 1)


async def test_short_answer_over_the_last_second_of_the_question_counts():
    call = Call()
    await call.ai_is_talking()
    call.now += 1.0  # half a second left
    await call.voice("Yes.")
    await call.goes_quiet()
    assert call.user_lines() == ["My answer.", "Yes."]
    await call.session.close()


async def test_short_answer_counts_if_the_ai_finished_meanwhile():
    call = Call(decision_ms=20)
    await call.ai_is_talking()
    await call.voice("Redis.")
    await asyncio.sleep(0.06)
    call.now += 5  # the rest of the reply was played
    await call.goes_quiet()
    assert call.user_lines() == ["My answer.", "Redis."]
    assert "audio.clear" not in [t for t, _ in call.audio_control()]
    await call.session.close()


async def test_any_word_counts_while_the_ai_is_still_silent():
    """Nobody nods at silence: the candidate is continuing their answer."""
    call = Call(llm=SilentLLM())
    await call.session.handle_text_input("My answer.")
    await asyncio.sleep(0)
    await call.voice("basically")
    assert call.audio_control() == [("audio.pause", 1), ("audio.clear", 1)]
    await call.session.close()


async def test_muting_while_paused_lets_the_ai_continue():
    call = Call(decision_ms=20)
    await call.ai_is_talking()
    await call.voice("")
    call.session.set_muted(True)
    await asyncio.sleep(0.06)
    assert call.audio_control() == [("audio.pause", 1), ("audio.resume", 1)]


async def test_typed_input_while_paused_clears_without_a_late_resume():
    call = Call(decision_ms=20)
    await call.ai_is_talking()
    await call.voice("")
    await call.session.handle_text_input("Typed instead.")
    await asyncio.sleep(0.06)
    assert call.audio_control() == [("audio.pause", 1), ("audio.clear", 1)]
    await call.session.close()


async def test_voice_after_the_ai_finished_is_a_normal_turn():
    call = Call()
    await call.ai_is_talking()
    call.now += 5
    await call.voice("Yes")
    await call.goes_quiet()
    assert call.audio_control() == []
    assert call.user_lines() == ["My answer.", "Yes"]
    await call.session.close()
