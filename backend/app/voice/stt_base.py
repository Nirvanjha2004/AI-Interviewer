from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from abc import ABC, abstractmethod
from collections import deque
from typing import Deque, List, Optional, Sequence, Tuple
from urllib.parse import quote

import websockets

logger = logging.getLogger(__name__)


class StreamingSTT(ABC):
    """Plug-in interface for 'The Ears' (Streaming Speech-to-Text)."""

    # True if words only appear when someone really spoke, so they can decide a barge-in.
    hears_real_words: bool = False
    # False while the provider cannot be reached, so the UI can offer typing instead.
    available: bool = True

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


class _LineDropped(Exception):
    """The Deepgram connection closed while we were waiting for a transcript."""


class DeepgramStreamingSTT(StreamingSTT):
    """Live cloud Streaming STT using Deepgram Nova-3 over WebSocket (16kHz linear16 PCM).

    `key_terms` are words it should expect, such as "Redis". They cost extra, only if given.

    Deepgram hangs up after about 10s without data, so KeepAlive messages are sent while idle.
    If the connection drops anyway, it is reopened and the audio of the current turn that has
    no final transcript yet is sent again. Connection problems are never raised to the caller.
    """

    hears_real_words = True

    MAX_UNCONFIRMED_CHUNKS = 3000  # one minute of 20ms chunks
    CONNECT_TIMEOUT_S = 3.0
    # At most: we stop waiting as soon as the last words arrive, normally within a second.
    # Results were seen to stall for about 5 seconds, and giving up then loses half an answer.
    FINALIZE_WAIT_S = 6.0
    # Finalize cuts a word that is still being processed. Deepgram normally ends the text by
    # itself once it hears the pause, so give it this long before asking.
    PAUSE_DETECTION_S = 0.5
    # A turn ends with 600ms of silence, so this much missing at the end holds no words.
    UNTRANSCRIBED_OK_S = 0.6

    def __init__(
        self,
        api_key: str,
        sample_rate: int = 16000,
        model: str = "nova-3",
        base_url: str = "wss://api.deepgram.com",
        keepalive_s: float = 4.0,
        retry_after_s: float = 5.0,
        key_terms: Sequence[str] = (),
    ) -> None:
        self._api_key = api_key
        self._sample_rate = sample_rate
        self._url = (
            f"{base_url}/v1/listen?model={model}"
            f"&encoding=linear16&sample_rate={sample_rate}&channels=1"
            f"&interim_results=true&punctuate=true&smart_format=true"
        ) + "".join(f"&keyterm={quote(term, safe='')}" for term in key_terms)
        self._keepalive_s = keepalive_s
        self._retry_after_s = retry_after_s
        self._ws = None
        self._tasks: List[asyncio.Task] = []
        self._latest_partial: str = ""
        self._final_segments: List[str] = []
        self._got_final = asyncio.Event()
        self._line_dropped = False
        # Audio of this turn without a final transcript: (where it ends on this connection, pcm)
        self._unconfirmed: Deque[Tuple[float, bytes]] = deque(maxlen=self.MAX_UNCONFIRMED_CHUNKS)
        self._sent_s: float = 0.0
        self._covered_s: float = 0.0  # audio with a final transcript on this connection
        self._turn_start_s: float = 0.0  # where this turn starts on this connection
        self._last_send: float = 0.0
        self._next_try: float = 0.0

    # ── connection ──────────────────────────────────────────────────────

    async def _connect(self) -> None:
        """Open a connection and send it the audio that still needs a transcript."""
        ws = await websockets.connect(
            self._url,
            additional_headers={"Authorization": f"Token {self._api_key}"},
            open_timeout=self.CONNECT_TIMEOUT_S,
        )
        self._ws = ws
        self._line_dropped = False
        self._sent_s = self._covered_s = self._turn_start_s = 0.0
        self._tasks = [
            asyncio.create_task(self._read_loop(ws)),
            asyncio.create_task(self._keepalive_loop(ws)),
        ]
        resend = [pcm for _, pcm in self._unconfirmed]
        self._unconfirmed.clear()
        for i, pcm in enumerate(resend):
            try:
                await self._send_audio(pcm)
            except Exception:
                self._unconfirmed.extend((self._sent_s, rest) for rest in resend[i + 1 :])
                raise

    async def _reconnect(self) -> bool:
        await self._disconnect()
        try:
            await self._connect()
        except (websockets.WebSocketException, OSError) as exc:  # includes timeouts
            logger.warning("Deepgram connection failed: %s", type(exc).__name__)
            await self._disconnect()
            self._next_try = time.monotonic() + self._retry_after_s
            self.available = False
            return False
        self.available = True
        return True

    async def _disconnect(self) -> None:
        for task in self._tasks:
            task.cancel()
        self._tasks = []
        ws, self._ws = self._ws, None
        if ws is not None:
            with contextlib.suppress(Exception):
                await ws.close()

    async def _send_audio(self, pcm_bytes: bytes) -> None:
        assert self._ws is not None
        self._sent_s += len(pcm_bytes) / 2 / self._sample_rate
        self._unconfirmed.append((self._sent_s, pcm_bytes))  # first, so a failed send is kept
        await self._ws.send(pcm_bytes)
        self._last_send = time.monotonic()

    async def _keepalive_loop(self, ws) -> None:
        with contextlib.suppress(websockets.ConnectionClosed):
            while True:
                idle_s = time.monotonic() - self._last_send
                if idle_s < self._keepalive_s:
                    await asyncio.sleep(self._keepalive_s - idle_s)
                    continue
                await ws.send(json.dumps({"type": "KeepAlive"}))
                self._last_send = time.monotonic()

    async def _read_loop(self, ws) -> None:
        with contextlib.suppress(websockets.ConnectionClosed):
            async for raw in ws:
                try:
                    self._handle_message(json.loads(raw))
                except Exception:  # noqa: BLE001 - one odd message must not stop the captions
                    logger.warning("Unreadable Deepgram message", exc_info=True)
        self._line_dropped = True
        self._got_final.set()  # wake up whoever waits for a transcript

    def _handle_message(self, msg: dict) -> None:
        channel = msg.get("channel")
        alts = (channel.get("alternatives") or []) if isinstance(channel, dict) else []
        if not alts:
            return
        covered_s = msg.get("start", 0.0) + msg.get("duration", 0.0)
        if 0 < covered_s <= self._turn_start_s + 1e-6:
            return  # late result for an earlier turn
        transcript = (alts[0].get("transcript") or "").strip()
        if msg.get("is_final"):
            self._covered_s = covered_s
            if transcript:
                self._final_segments.append(transcript)
                self._latest_partial = " ".join(self._final_segments)
            while self._unconfirmed and self._unconfirmed[0][0] <= covered_s + 1e-6:
                self._unconfirmed.popleft()
        elif transcript:
            self._latest_partial = " ".join([*self._final_segments, transcript])
        if msg.get("is_final"):
            self._got_final.set()

    # ── StreamingSTT ────────────────────────────────────────────────────

    def start_turn(self) -> None:
        self._latest_partial = ""
        self._final_segments = []
        self._unconfirmed.clear()
        self._turn_start_s = self._sent_s

    async def feed_audio(self, pcm_bytes: bytes) -> Optional[str]:
        if self._ws is not None:
            try:
                await self._send_audio(pcm_bytes)
            except websockets.ConnectionClosed:
                await self._reconnect()
        else:
            self._unconfirmed.append((self._sent_s, pcm_bytes))
            if time.monotonic() >= self._next_try:
                await self._reconnect()
        return self._latest_partial or None

    async def finalize(self) -> str:
        await self._flush()
        text = self._latest_partial  # final segments, plus any words not final yet
        self.start_turn()
        return text

    async def _flush(self) -> None:
        """Ask for the transcript of the audio that has none yet, and wait for it."""
        if self._unconfirmed:
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._finalize_with_retry(), timeout=self.FINALIZE_WAIT_S)

    async def _finalize_with_retry(self) -> None:
        for _ in range(2):  # the second try is for a line that dropped
            if self._ws is None and not await self._reconnect():
                return
            try:
                await self._finalize_all()
                return
            except (websockets.ConnectionClosed, _LineDropped):
                await self._disconnect()

    async def _finalize_all(self) -> None:
        """Return once all speech of this turn has a final transcript."""
        assert self._ws is not None
        while not self._all_transcribed():
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._wait_until_transcribed(), self.PAUSE_DETECTION_S)
                return
            self._got_final.clear()
            await self._ws.send(json.dumps({"type": "Finalize"}))
            await self._next_final()

    async def _wait_until_transcribed(self) -> None:
        while not self._all_transcribed():
            self._got_final.clear()
            await self._next_final()

    async def _next_final(self) -> None:
        if not self._line_dropped:
            await self._got_final.wait()
        if self._line_dropped:
            raise _LineDropped

    def _all_transcribed(self) -> bool:
        waiting_s = self._sent_s - max(self._covered_s, self._turn_start_s)
        return not self._unconfirmed or (
            self._covered_s > self._turn_start_s and waiting_s <= self.UNTRANSCRIBED_OK_S + 1e-6
        )

    async def close(self) -> None:
        if self._ws is not None:
            with contextlib.suppress(Exception):
                await self._ws.send(json.dumps({"type": "CloseStream"}))
        await self._disconnect()
