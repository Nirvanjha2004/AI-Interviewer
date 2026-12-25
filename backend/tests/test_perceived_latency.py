"""Phase 1 follow-up #5: also report the silence the candidate actually sat through."""

from __future__ import annotations

import numpy as np
import pytest

from app.voice.latency_tracker import LatencyTracker
from app.voice.llm_base import MockStreamingLLM
from app.voice.session import VoiceSession
from app.voice.stt_base import MockStreamingSTT
from app.voice.tts_base import MockStreamingTTS
from app.voice.vad import VoiceActivityDetector


def test_perceived_latency_adds_the_end_of_turn_wait_and_leaves_ttfa_alone():
    clock = [10.0]
    tracker = LatencyTracker(clock=lambda: clock[0])
    tracker.mark_user_speech_ended(turn_id=1, silence_ms=600)
    clock[0] = 10.48
    metrics = tracker.mark_tts_first_audio(turn_id=1)
    assert metrics.ttfa_ms == pytest.approx(480.0)
    assert metrics.perceived_ms == pytest.approx(1080.0)


async def _metrics(drive) -> dict:
    events: list[dict] = []

    async def emit(event: dict) -> None:
        events.append(event)

    session = VoiceSession(
        emit=emit, vad=VoiceActivityDetector(end_of_turn_silence_ms=400), stt=MockStreamingSTT(),
        llm=MockStreamingLLM(token_delay_s=0), tts=MockStreamingTTS(chunk_delay_s=0),
    )
    await drive(session)
    await session.wait_idle()
    return next(e for e in events if e["type"] == "metrics.turn")


async def test_spoken_turn_reports_the_configured_wait():
    async def drive(session: VoiceSession) -> None:
        for _ in range(10):
            await session.handle_audio_chunk(np.full(320, 8000, dtype=np.int16).tobytes())
        for _ in range(20):
            await session.handle_audio_chunk(bytes(640))

    event = await _metrics(drive)
    assert event["perceived_ms"] == pytest.approx(event["ttfa_ms"] + 400, abs=0.1)


async def test_typed_turn_has_no_end_of_turn_wait():
    event = await _metrics(lambda session: session.handle_text_input("Hello."))
    assert event["perceived_ms"] == event["ttfa_ms"]
