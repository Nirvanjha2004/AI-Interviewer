from __future__ import annotations

import asyncio
import json
from abc import ABC, abstractmethod
from typing import List, Optional

import websockets


class StreamingSTT(ABC):
    """Plug-in interface for 'The Ears' (Streaming Speech-to-Text)."""

    # True if words only appear when someone really spoke, so they can decide a barge-in.
    hears_real_words: bool = False

    @abstractmethod
    def start_turn(self) -> None:
        """Reset turn buffer when the candidate begins a new utterance."""

    @abstractmethod
    async def feed_audio(self, pcm_bytes: bytes) -> Optional[str]:
        """Accept a 20ms 16kHz PCM audio slice; optionally return updated partial text."""

    @abstractmethod
    async def finalize(self) -> str:
        """Flush any remaining audio and return the locked-in final transcript."""

    async def close(self) -> None:
        """Clean up any open upstream connections."""


class MockStreamingSTT(StreamingSTT):
    """Zero-key local dev & TDD transcriber.

    Streams progressive partial words as PCM audio arrives so you can test live
    captions, turn-taking, and barge-in offline without spending API credits.
    """

    DEFAULT_UTTERANCES = [
        "I built a high-throughput backend service in Python and scaled Postgres.",
        "We added Redis caching and reduced our p95 API latency by sixty percent.",
        "When traffic spiked during a launch, we used rate limiting and retry queues.",
        "I focused on automated tests and clear monitoring so issues were caught early.",
    ]

    def __init__(self, scripted_utterances: Optional[List[str]] = None) -> None:
        self._utterances = list(scripted_utterances or self.DEFAULT_UTTERANCES)
        self._turn_index = 0
        self._chunk_count = 0
        self._current_text = ""
        self._last_partial = ""

    def start_turn(self) -> None:
        self._current_text = self._utterances[self._turn_index % len(self._utterances)]
        self._turn_index += 1
        self._chunk_count = 0
        self._last_partial = ""

    async def feed_audio(self, pcm_bytes: bytes) -> Optional[str]:
        if not self._current_text:
            self.start_turn()
        self._chunk_count += 1
        words = self._current_text.split()
        # Reveal ~1 word every 3 audio chunks (~60ms) to simulate live captions
        visible_words = min(len(words), max(1, self._chunk_count // 3))
        partial = " ".join(words[:visible_words])
        if partial != self._last_partial:
            self._last_partial = partial
            return partial
        return None

    async def finalize(self) -> str:
        final_text = self._current_text.strip()
        self._current_text = ""
        self._last_partial = ""
        self._chunk_count = 0
        return final_text


class DeepgramStreamingSTT(StreamingSTT):
    """Live cloud Streaming STT using Deepgram Nova-2 over WebSocket (16kHz linear16 PCM)."""

    hears_real_words = True

    def __init__(self, api_key: str, sample_rate: int = 16000, model: str = "nova-2") -> None:
        self._api_key = api_key
        self._sample_rate = sample_rate
        self._model = model
        self._ws = None
        self._reader_task: Optional[asyncio.Task] = None
        self._latest_partial: str = ""
        self._final_segments: List[str] = []

    async def _ensure_connected(self) -> None:
        if self._ws is not None:
            return
        url = (
            f"wss://api.deepgram.com/v1/listen?model={self._model}"
            f"&encoding=linear16&sample_rate={self._sample_rate}&channels=1"
            f"&interim_results=true&punctuate=true&smart_format=true"
        )
        self._ws = await websockets.connect(
            url, additional_headers={"Authorization": f"Token {self._api_key}"}
        )
        self._reader_task = asyncio.create_task(self._read_loop())

    async def _read_loop(self) -> None:
        assert self._ws is not None
        try:
            async for raw in self._ws:
                msg = json.loads(raw)
                channel = msg.get("channel") or {}
                alts = channel.get("alternatives") or []
                if not alts:
                    continue
                transcript = (alts[0].get("transcript") or "").strip()
                if not transcript:
                    continue
                if msg.get("is_final"):
                    self._final_segments.append(transcript)
                    self._latest_partial = " ".join(self._final_segments)
                else:
                    prefix = " ".join(self._final_segments)
                    self._latest_partial = f"{prefix} {transcript}".strip()
        except Exception:
            pass

    def start_turn(self) -> None:
        self._latest_partial = ""
        self._final_segments = []

    async def feed_audio(self, pcm_bytes: bytes) -> Optional[str]:
        await self._ensure_connected()
        assert self._ws is not None
        await self._ws.send(pcm_bytes)
        return self._latest_partial or None

    async def finalize(self) -> str:
        if self._ws is not None:
            try:
                await self._ws.send(json.dumps({"type": "Finalize"}))
                await asyncio.sleep(0.08)
            except Exception:
                pass
        text = " ".join(self._final_segments).strip() or self._latest_partial.strip()
        self.start_turn()
        return text

    async def close(self) -> None:
        if self._reader_task:
            self._reader_task.cancel()
        if self._ws:
            try:
                await self._ws.send(json.dumps({"type": "CloseStream"}))
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
