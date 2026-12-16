from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from typing import AsyncIterator

import httpx
import numpy as np


class StreamingTTS(ABC):
    """Plug-in interface for 'The Mouth' (Streaming Text-to-Speech -> 16-bit mono PCM)."""

    sample_rate: int = 16000

    @abstractmethod
    async def stream_audio(self, text: str) -> AsyncIterator[bytes]:
        """Yield raw 16-bit mono PCM audio chunks for `text`."""
        yield b""  # pragma: no cover


class MockStreamingTTS(StreamingTTS):
    """Zero-key local dev & TDD voice synthesizer.

    Emits smooth, soft 16-bit PCM audio slices paced near real-time so you can
    hear playback in the browser and test instant <150ms barge-in with $0 cost.
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        chunk_ms: int = 20,
        chunk_delay_s: float = 0.015,
    ) -> None:
        self.sample_rate = sample_rate
        self.chunk_ms = chunk_ms
        self.chunk_delay_s = chunk_delay_s
        self._samples_per_chunk = int(sample_rate * chunk_ms / 1000)

    async def stream_audio(self, text: str) -> AsyncIterator[bytes]:
        words = max(1, len(text.split()))
        # Produce ~10 chunks (~200ms) per word so multi-word sentences give plenty of barge-in window
        total_chunks = min(120, max(8, words * 8))
        phase = 0.0
        for idx in range(total_chunks):
            # Gentle alternating warm frequencies so it sounds like a pleasant soft chime
            freq = 330.0 if (idx // 8) % 2 == 0 else 392.0
            t = (np.arange(self._samples_per_chunk) / self.sample_rate) + phase
            phase += self._samples_per_chunk / self.sample_rate
            envelope = 0.12
            wave = (envelope * np.sin(2 * np.pi * freq * t) * 32767).astype(np.int16)
            yield wave.tobytes()
            if self.chunk_delay_s > 0:
                await asyncio.sleep(self.chunk_delay_s)


class OpenAIStreamingTTS(StreamingTTS):
    """Streams live 24kHz/16kHz PCM audio from OpenAI's streaming TTS endpoint."""

    def __init__(self, api_key: str, model: str = "gpt-4o-mini-tts", voice: str = "alloy") -> None:
        self._api_key = api_key
        self._model = model
        self._voice = voice
        self.sample_rate = 24000

    async def stream_audio(self, text: str) -> AsyncIterator[bytes]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "voice": self._voice,
            "input": text,
            "response_format": "pcm",
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            async with client.stream(
                "POST", "https://api.openai.com/v1/audio/speech", headers=headers, json=payload
            ) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes(chunk_size=1920):
                    if chunk:
                        yield chunk


class DeepgramAuraStreamingTTS(StreamingTTS):
    """Streams live 16kHz linear16 PCM audio from Deepgram Aura TTS."""

    def __init__(self, api_key: str, model: str = "aura-asteria-en", sample_rate: int = 16000) -> None:
        self._api_key = api_key
        self._model = model
        self.sample_rate = sample_rate

    async def stream_audio(self, text: str) -> AsyncIterator[bytes]:
        url = (
            f"https://api.deepgram.com/v1/speak?model={self._model}"
            f"&encoding=linear16&sample_rate={self.sample_rate}&container=none"
        )
        headers = {
            "Authorization": f"Token {self._api_key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            async with client.stream("POST", url, headers=headers, json={"text": text}) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes(chunk_size=1280):
                    if chunk:
                        yield chunk
