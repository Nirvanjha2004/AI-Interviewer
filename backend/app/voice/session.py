from __future__ import annotations

import asyncio
import base64
import contextlib
import uuid
from typing import Awaitable, Callable, Dict, List, Optional

from app.voice.latency_tracker import LatencyTracker
from app.voice.llm_base import SentenceChunker, StreamingLLM
from app.voice.protocol import (
    AITextDeltaEvent,
    AudioChunkEvent,
    AudioClearEvent,
    MetricsTurnEvent,
    STTFinalEvent,
    STTPartialEvent,
    VADStatusEvent,
)
from app.voice.stt_base import StreamingSTT
from app.voice.tts_base import StreamingTTS
from app.voice.vad import VADEventType, VoiceActivityDetector

EventEmitter = Callable[[dict], Awaitable[None]]


class VoiceSession:
    """Manages one live Phase 1 voice call: Listening -> Thinking -> Speaking -> Barge-In."""

    def __init__(
        self,
        emit: EventEmitter,
        vad: VoiceActivityDetector,
        stt: StreamingSTT,
        llm: StreamingLLM,
        tts: StreamingTTS,
        latency: Optional[LatencyTracker] = None,
        session_id: Optional[str] = None,
    ) -> None:
        self.session_id = session_id or str(uuid.uuid4())
        self._emit = emit
        self.vad = vad
        self.stt = stt
        self.llm = llm
        self.tts = tts
        self.latency = latency or LatencyTracker()

        self.history: List[Dict[str, str]] = []
        self.muted: bool = False
        self.is_ai_speaking: bool = False
        self.current_turn_id: int = 0

        self._active_response_task: Optional[asyncio.Task] = None
        self._active_spoken_clauses: List[str] = []
        self._cancelled_turn_ids: set[int] = set()
        self._listening_turn_id: int = 0

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        if muted and self.vad.is_speaking:
            self.vad.reset()

    async def handle_audio_chunk(self, pcm_bytes: bytes) -> None:
        """Process one incoming 20ms 16kHz mono PCM mic slice."""
        if self.muted or not pcm_bytes:
            return

        events = self.vad.process_chunk(pcm_bytes, ai_is_speaking=self.is_ai_speaking)

        if VADEventType.BARGE_IN in events:
            await self.cancel_active_response(reason="barge_in")

        if VADEventType.SPEECH_START in events:
            self._listening_turn_id = self.current_turn_id + 1
            self.stt.start_turn()
            await self._emit(VADStatusEvent(speaking=True).model_dump())

        if self.vad.is_speaking:
            partial = await self.stt.feed_audio(pcm_bytes)
            if partial:
                await self._emit(
                    STTPartialEvent(turn_id=self._listening_turn_id, text=partial).model_dump()
                )

        if VADEventType.SPEECH_END in events:
            await self._emit(VADStatusEvent(speaking=False).model_dump())
            turn_id = self._next_turn_id()
            self.latency.mark_user_speech_ended(turn_id)
            final_text = (await self.stt.finalize()).strip()
            self.latency.mark_stt_final(turn_id)
            if final_text:
                await self._emit(STTFinalEvent(turn_id=turn_id, text=final_text).model_dump())
                await self._start_ai_response(turn_id, final_text)

    async def handle_text_input(self, text: str) -> None:
        """Allow typed/dev input through the exact same LLM -> Streaming TTS -> Barge-In pipe."""
        cleaned = text.strip()
        if not cleaned:
            return
        if self.is_ai_speaking or (
            self._active_response_task and not self._active_response_task.done()
        ):
            await self.cancel_active_response(reason="new_input")

        turn_id = self._next_turn_id()
        self.latency.mark_user_speech_ended(turn_id)
        self.latency.mark_stt_final(turn_id)
        await self._emit(STTFinalEvent(turn_id=turn_id, text=cleaned).model_dump())
        await self._start_ai_response(turn_id, cleaned)

    async def cancel_active_response(self, reason: str = "barge_in") -> None:
        """Stop LLM + TTS immediately and tell the browser to clear queued audio (<150ms)."""
        cancelled_turn_id = self.current_turn_id
        self._cancelled_turn_ids.add(cancelled_turn_id)
        task = self._active_response_task

        if task and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

        self._active_response_task = None
        self.is_ai_speaking = False
        await self._emit(AudioClearEvent(turn_id=cancelled_turn_id, reason=reason).model_dump())

    async def wait_idle(self, timeout: float = 5.0) -> None:
        """Wait until any active AI reply finishes (useful for tests & clean shutdown)."""
        task = self._active_response_task
        if task and not task.done():
            await asyncio.wait_for(asyncio.shield(task), timeout=timeout)

    async def close(self) -> None:
        task = self._active_response_task
        if task and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._active_response_task = None
        self.is_ai_speaking = False
        await self.stt.close()

    def _next_turn_id(self) -> int:
        self.current_turn_id += 1
        return self.current_turn_id

    async def _start_ai_response(self, turn_id: int, user_text: str) -> None:
        self.history.append({"role": "user", "content": user_text})
        self._active_spoken_clauses = []
        self._active_response_task = asyncio.create_task(
            self._run_ai_response(turn_id=turn_id)
        )

    async def _run_ai_response(self, turn_id: int) -> None:
        chunker = SentenceChunker(min_comma_words=8)
        audio_seq = 0
        first_token_recorded = False
        self.is_ai_speaking = True

        async def speak_clause(clause: str) -> None:
            nonlocal audio_seq
            if turn_id in self._cancelled_turn_ids:
                return
            self._active_spoken_clauses.append(clause)
            async for pcm in self.tts.stream_audio(clause):
                if turn_id in self._cancelled_turn_ids:
                    return
                audio_seq += 1
                metrics = self.latency.mark_tts_first_audio(turn_id)
                if metrics is not None:
                    await self._emit(
                        MetricsTurnEvent(
                            turn_id=metrics.turn_id,
                            stt_ms=metrics.stt_ms,
                            llm_ttft_ms=metrics.llm_ttft_ms,
                            tts_ttfa_ms=metrics.tts_ttfa_ms,
                            ttfa_ms=metrics.ttfa_ms,
                        ).model_dump()
                    )
                await self._emit(
                    AudioChunkEvent(
                        turn_id=turn_id,
                        seq=audio_seq,
                        sample_rate=self.tts.sample_rate,
                        pcm_b64=base64.b64encode(pcm).decode("ascii"),
                    ).model_dump()
                )

        try:
            async for token in self.llm.stream_reply(self.history):
                if turn_id in self._cancelled_turn_ids:
                    return
                if not first_token_recorded:
                    self.latency.mark_llm_first_token(turn_id)
                    first_token_recorded = True

                await self._emit(AITextDeltaEvent(turn_id=turn_id, text=token).model_dump())

                for clause in chunker.feed(token):
                    await speak_clause(clause)

            for tail in chunker.flush():
                await speak_clause(tail)
        except asyncio.CancelledError:
            raise
        finally:
            # Record ONLY what was actually handed to the speaker before any interruption
            spoken_text = " ".join(self._active_spoken_clauses).strip()
            if spoken_text:
                self.history.append({"role": "assistant", "content": spoken_text})
            self._active_spoken_clauses = []
            if self.current_turn_id == turn_id:
                self.is_ai_speaking = False
