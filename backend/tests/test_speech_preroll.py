"""Phase 1 follow-up #2: audio heard while the VAD is still deciding must reach STT."""

from __future__ import annotations

import numpy as np

from app.voice.llm_base import MockStreamingLLM
from app.voice.playback import ReplyPlayback
from app.voice.session import VoiceSession
from app.voice.stt_base import MockStreamingSTT
from app.voice.tts_base import MockStreamingTTS
from app.voice.vad import VoiceActivityDetector


class RecordingSTT(MockStreamingSTT):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list = []

    def start_turn(self) -> None:
        self.calls.append("start")
        super().start_turn()

    async def feed_audio(self, pcm_bytes: bytes):
        self.calls.append(pcm_bytes)
        return await super().feed_audio(pcm_bytes)


def tone(level: int) -> bytes:
    return np.full(320, level, dtype=np.int16).tobytes()


def make_session() -> tuple[VoiceSession, RecordingSTT, list[dict]]:
    events: list[dict] = []

    async def emit(event: dict) -> None:
        events.append(event)

    stt = RecordingSTT()
    session = VoiceSession(
        emit=emit, vad=VoiceActivityDetector(), stt=stt,
        llm=MockStreamingLLM(token_delay_s=0), tts=MockStreamingTTS(chunk_delay_s=0),
    )
    return session, stt, events


async def test_stt_gets_every_chunk_from_the_first_word_in_order():
    session, stt, _ = make_session()
    voiced = [tone(5000 + i) for i in range(14)]  # each chunk is distinguishable
    for chunk in voiced:
        await session.handle_audio_chunk(chunk)
    assert stt.calls == ["start", *voiced]


async def test_preroll_includes_the_quiet_word_onset_but_is_bounded():
    session, stt, _ = make_session()
    quiet = [tone(i) for i in range(100)]
    voiced = [tone(5000 + i) for i in range(10)]
    for chunk in [*quiet, *voiced]:
        await session.handle_audio_chunk(chunk)
    assert stt.calls == ["start", *quiet[-42:], *voiced]  # one second up to the chunk that confirms


async def test_preroll_is_short_while_the_ai_talks():
    """It may hold the AI's own voice from the speakers."""
    session, stt, _ = make_session()
    session._reply = ReplyPlayback(turn_id=0)
    session._reply.add_chunk(0, 60.0, now=session._clock())
    chunks = [*(tone(i) for i in range(100)), *(tone(5000 + i) for i in range(10))]
    for chunk in chunks:
        await session.handle_audio_chunk(chunk)
    assert stt.calls == ["start", *chunks[-20:]]


async def test_preroll_is_not_replayed_in_the_next_turn():
    session, stt, _ = make_session()
    for _ in range(10):
        await session.handle_audio_chunk(tone(5000))
    for _ in range(30):
        await session.handle_audio_chunk(tone(0))
    await session.close()
    stt.calls.clear()
    second = [tone(6000 + i) for i in range(10)]
    for chunk in second:
        await session.handle_audio_chunk(chunk)
    assert stt.calls == ["start", *second]


async def test_muting_drops_the_preroll():
    session, stt, _ = make_session()
    for _ in range(5):
        await session.handle_audio_chunk(tone(5000))
    session.set_muted(True)
    session.set_muted(False)
    after = [tone(6000 + i) for i in range(10)]
    for chunk in after:
        await session.handle_audio_chunk(chunk)
    assert stt.calls == ["start", *after]


async def test_preroll_sends_one_caption_not_a_burst():
    session, _, events = make_session()
    for _ in range(8):
        await session.handle_audio_chunk(tone(5000))
    assert len([e for e in events if e["type"] == "stt.partial"]) == 1
