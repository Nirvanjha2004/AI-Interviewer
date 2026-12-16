from __future__ import annotations

import asyncio

import pytest

from app.voice.llm_base import MockStreamingLLM, SentenceChunker
from app.voice.stt_base import MockStreamingSTT
from app.voice.tts_base import MockStreamingTTS


def test_sentence_chunker_splits_on_punctuation_and_long_commas():
    chunker = SentenceChunker(min_comma_words=8)
    emitted: list[str] = []

    tokens = [
        "That ", "makes ", "sense. ",
        "When ", "you ", "scaled ", "your ", "Redis ", "cluster ", "across ", "three ", "regions, ",
        "what ", "broke ", "first?",
        " Trailing thought",
    ]
    for tok in tokens:
        emitted.extend(chunker.feed(tok))
    emitted.extend(chunker.flush())

    assert emitted == [
        "That makes sense.",
        "When you scaled your Redis cluster across three regions,",
        "what broke first?",
        "Trailing thought",
    ]


@pytest.mark.asyncio
async def test_mock_streaming_stt_emits_partials_and_final():
    stt = MockStreamingSTT(scripted_utterances=["I built a payment retry queue in Python."])
    stt.start_turn()

    partials: list[str] = []
    for _ in range(10):
        partial = await stt.feed_audio(b"\x01\x00" * 320)
        if partial:
            partials.append(partial)

    final_text = await stt.finalize()
    assert len(partials) >= 1
    assert final_text == "I built a payment retry queue in Python."


@pytest.mark.asyncio
async def test_mock_streaming_llm_streams_short_spoken_reply():
    llm = MockStreamingLLM(token_delay_s=0.0)
    chunks: list[str] = []
    async for token in llm.stream_reply(
        history=[{"role": "user", "content": "I scaled our Postgres database."}]
    ):
        chunks.append(token)

    reply = "".join(chunks).strip()
    assert len(reply) > 15
    assert "**" not in reply  # Spoken English, no markdown formatting


@pytest.mark.asyncio
async def test_mock_streaming_tts_yields_valid_pcm_chunks_and_supports_cancellation():
    tts = MockStreamingTTS(sample_rate=16000, chunk_ms=20, chunk_delay_s=0.01)
    chunks: list[bytes] = []

    async for pcm in tts.stream_audio("Hello, welcome to your mock interview."):
        chunks.append(pcm)
        if len(chunks) >= 3:
            break  # Simulate mid-stream barge-in stop

    assert len(chunks) == 3
    # 20ms at 16kHz 16-bit mono = 320 samples * 2 bytes = 640 bytes
    assert all(len(c) == 640 for c in chunks)
