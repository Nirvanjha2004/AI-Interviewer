from __future__ import annotations

import asyncio
import time
from typing import AsyncIterator, Dict, List

import numpy as np
import pytest

from app.voice.llm_base import MockStreamingLLM, StreamingLLM
from app.voice.session import VoiceSession
from app.voice.stt_base import MockStreamingSTT
from app.voice.tts_base import MockStreamingTTS
from app.voice.vad import VoiceActivityDetector


def make_pcm(amplitude: float, duration_ms: int = 20, sample_rate: int = 16000) -> bytes:
    n = int(sample_rate * duration_ms / 1000)
    t = np.arange(n) / sample_rate
    return (amplitude * np.sin(2 * np.pi * 440.0 * t) * 32767).astype(np.int16).tobytes()


class SlowMultiSentenceLLM(StreamingLLM):
    """Yields 3 distinct sentences slowly so tests can interrupt right after sentence #1."""

    async def stream_reply(self, history: List[Dict[str, str]]) -> AsyncIterator[str]:
        sentences = [
            "First sentence spoken out loud. ",
            "Second sentence should be cut off by barge in. ",
            "Third sentence must never appear in history.",
        ]
        for sentence in sentences:
            for word in sentence.split(" "):
                if not word:
                    continue
                yield word + " "
                await asyncio.sleep(0.02)


@pytest.mark.asyncio
async def test_full_voice_turn_streams_vad_stt_llm_tts_and_ttfa_metrics():
    emitted: list[dict] = []

    async def emit(event: dict) -> None:
        emitted.append(event)

    session = VoiceSession(
        emit=emit,
        vad=VoiceActivityDetector(barge_in_ms=100, end_of_turn_silence_ms=120),
        stt=MockStreamingSTT(scripted_utterances=["I scaled Redis across regions."]),
        llm=MockStreamingLLM(token_delay_s=0.0),
        tts=MockStreamingTTS(chunk_delay_s=0.0),
    )

    speech = make_pcm(0.30)
    silence = make_pcm(0.0)

    # Candidate speaks for 200ms (10 chunks), then pauses 140ms (7 chunks)
    for _ in range(10):
        await session.handle_audio_chunk(speech)
    for _ in range(7):
        await session.handle_audio_chunk(silence)

    await session.wait_idle(timeout=2.0)

    types = [e["type"] for e in emitted]
    assert "vad.status" in types
    assert "stt.partial" in types
    assert "stt.final" in types
    assert "ai.text_delta" in types
    assert "audio.chunk" in types
    assert "metrics.turn" in types

    final_ev = next(e for e in emitted if e["type"] == "stt.final")
    assert final_ev["text"] == "I scaled Redis across regions."

    metrics_ev = next(e for e in emitted if e["type"] == "metrics.turn")
    assert metrics_ev["turn_id"] == final_ev["turn_id"]
    assert metrics_ev["ttfa_ms"] >= 0.0

    # Conversation history has both user turn and full assistant reply
    assert len(session.history) == 2
    assert session.history[0]["role"] == "user"
    assert session.history[1]["role"] == "assistant"


@pytest.mark.asyncio
async def test_barge_in_cancels_active_ai_speech_emits_audio_clear_and_trims_history():
    emitted: list[dict] = []
    first_audio_seen = asyncio.Event()

    async def emit(event: dict) -> None:
        emitted.append(event)
        if event["type"] == "audio.chunk":
            first_audio_seen.set()

    session = VoiceSession(
        emit=emit,
        vad=VoiceActivityDetector(barge_in_ms=100, end_of_turn_silence_ms=120),
        stt=MockStreamingSTT(
            scripted_utterances=[
                "My first answer.",
                "Wait actually let me clarify my point.",
            ]
        ),
        llm=SlowMultiSentenceLLM(),
        tts=MockStreamingTTS(chunk_delay_s=0.0),
    )

    speech = make_pcm(0.35)
    silence = make_pcm(0.0)

    # Turn 1: trigger AI response via text input or speech
    await session.handle_text_input("My first answer.")
    await asyncio.wait_for(first_audio_seen.wait(), timeout=2.0)

    # Confirm AI is actively speaking Turn 1
    assert session.is_ai_speaking is True
    cancelled_turn_id = session.current_turn_id

    # Candidate interrupts mid-sentence! (140ms > 100ms barge-in threshold)
    t_barge_start = time.perf_counter()
    for _ in range(7):
        await session.handle_audio_chunk(speech)
    barge_stop_ms = (time.perf_counter() - t_barge_start) * 1000.0

    # Assert instant stop (< 150ms) and audio.clear event
    assert barge_stop_ms < 150.0
    clear_events = [e for e in emitted if e["type"] == "audio.clear"]
    assert len(clear_events) == 1
    assert clear_events[0]["turn_id"] == cancelled_turn_id
    assert clear_events[0]["reason"] == "barge_in"

    # Wait briefly and verify ZERO stale audio chunks arrive for the cancelled turn after audio.clear
    clear_idx = next(i for i, e in enumerate(emitted) if e["type"] == "audio.clear")
    await asyncio.sleep(0.08)
    stale_after_clear = [
        e for e in emitted[clear_idx + 1 :]
        if e["type"] == "audio.chunk" and e["turn_id"] == cancelled_turn_id
    ]
    assert stale_after_clear == []

    # Verify history only kept what was spoken before interruption (never sentence #3!)
    assistant_msgs = [m["content"] for m in session.history if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    assert "Third sentence must never appear" not in assistant_msgs[0]

    # Finish candidate's interrupting utterance so Turn 2 completes cleanly
    for _ in range(7):
        await session.handle_audio_chunk(silence)
    await session.wait_idle(timeout=3.0)
    turn2_metrics = [e for e in emitted if e["type"] == "metrics.turn" and e["turn_id"] == 2]
    assert len(turn2_metrics) == 1
    await session.close()


@pytest.mark.asyncio
async def test_muted_mic_ignores_incoming_audio():
    emitted: list[dict] = []

    async def emit(event: dict) -> None:
        emitted.append(event)

    session = VoiceSession(
        emit=emit,
        vad=VoiceActivityDetector(barge_in_ms=60, end_of_turn_silence_ms=80),
        stt=MockStreamingSTT(),
        llm=MockStreamingLLM(token_delay_s=0.0),
        tts=MockStreamingTTS(chunk_delay_s=0.0),
    )
    session.set_muted(True)

    speech = make_pcm(0.40)
    for _ in range(10):
        await session.handle_audio_chunk(speech)

    assert emitted == []
    await session.close()
