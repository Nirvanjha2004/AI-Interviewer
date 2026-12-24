from __future__ import annotations

import asyncio
import base64
import contextlib
import logging
import uuid
from typing import TYPE_CHECKING, Awaitable, Callable, Dict, List, Optional, Set

from app.voice.latency_tracker import LatencyTracker
from app.voice.llm_base import SentenceChunker, StreamingLLM
from app.voice.protocol import (
    AITextDeltaEvent,
    AudioChunkEvent,
    AudioClearEvent,
    InterviewScorecardEvent,
    MemoryUpdatedEvent,
    MetricsTurnEvent,
    STTFinalEvent,
    STTPartialEvent,
    ScorerTurnEvaluatedEvent,
    StageChangedEvent,
    TelemetryLLMCallEvent,
    VADStatusEvent,
)
from app.voice.stt_base import StreamingSTT
from app.voice.tts_base import StreamingTTS
from app.voice.vad import VADEventType, VoiceActivityDetector

if TYPE_CHECKING:
    from app.agents.schemas import FinalScorecard
    from app.agents.scorer import ScorerAgent
    from app.agents.state_machine import InterviewStateMachine

EventEmitter = Callable[[dict], Awaitable[None]]
# Phase 4: (scorecard, candidate_turns) -> memory audit entries (as dicts)
WrapUpHook = Callable[["FinalScorecard", List[str]], Awaitable[List[dict]]]


class VoiceSession:
    """Manages one live voice call: Listening -> Thinking -> Speaking -> Barge-In,
    optionally backed by Phase 2's State Machine + async Silent Scorer Agent.
    """

    def __init__(
        self,
        emit: EventEmitter,
        vad: VoiceActivityDetector,
        stt: StreamingSTT,
        llm: StreamingLLM,
        tts: StreamingTTS,
        latency: Optional[LatencyTracker] = None,
        session_id: Optional[str] = None,
        state_machine: Optional[InterviewStateMachine] = None,
        scorer: Optional[ScorerAgent] = None,
        on_wrap_up: Optional[WrapUpHook] = None,
    ) -> None:
        self.session_id = session_id or str(uuid.uuid4())
        self._emit = emit
        self.vad = vad
        self.stt = stt
        self.llm = llm
        self.tts = tts
        self.latency = latency or LatencyTracker()
        self.state_machine = state_machine
        self.scorer = scorer
        self.on_wrap_up = on_wrap_up

        self.history: List[Dict[str, str]] = []
        self.muted: bool = False
        self.is_ai_speaking: bool = False
        self.current_turn_id: int = 0

        self._active_response_task: Optional[asyncio.Task] = None
        self._active_spoken_clauses: List[str] = []
        self._cancelled_turn_ids: set[int] = set()
        self._listening_turn_id: int = 0
        self._bg_tasks: Set[asyncio.Task] = set()
        self._last_question_asked: str = ""
        self._scorecard_emitted: bool = False
        # Batch 4: playback marks. turn_id -> last audio seq the browser finished playing,
        # and for the current reply, the last seq of each clause.
        self._played_seq: Dict[int, int] = {}
        self._clause_end_seq: List[int] = []

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        if muted and self.vad.is_speaking:
            self.vad.reset()

    async def send_opening_greeting(self) -> None:
        """Emit initial INTRO stage and speak the opening greeting when a Prep Sheet is active."""
        if self.state_machine is None:
            return
        await self._emit(
            StageChangedEvent(
                stage=self.state_machine.stage.value,
                topic=self.state_machine.current_topic,
                question_index=0,
                total_questions=len(self.state_machine.plan.core_questions),
                reason="session_started",
            ).model_dump()
        )
        greeting = (
            self.llm.build_opening_greeting()
            if hasattr(self.llm, "build_opening_greeting")
            else "Welcome to your mock interview. Tell me a little about your recent work."
        )
        self._last_question_asked = greeting
        self.history.append({"role": "assistant", "content": greeting})
        turn_id = 0
        await self._emit(AITextDeltaEvent(turn_id=turn_id, text=greeting).model_dump())

        seq = 0
        async for pcm in self.tts.stream_audio(greeting):
            seq += 1
            await self._emit(
                AudioChunkEvent(
                    turn_id=turn_id,
                    seq=seq,
                    sample_rate=self.tts.sample_rate,
                    pcm_b64=base64.b64encode(pcm).decode("ascii"),
                ).model_dump()
            )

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

    async def wait_background_tasks(self, timeout: float = 5.0) -> None:
        """Wait for async Silent Scorer tasks to settle."""
        pending = [t for t in list(self._bg_tasks) if not t.done()]
        if pending:
            await asyncio.wait_for(asyncio.gather(*pending, return_exceptions=True), timeout=timeout)

    def handle_playback_mark(self, turn_id: int, seq: int) -> None:
        """The browser finished playing chunk `seq` of `turn_id` (used to trim history on barge-in)."""
        self._played_seq[turn_id] = max(seq, self._played_seq.get(turn_id, -1))

    async def _safe_emit(self, event: dict) -> None:
        """Background work must not die because the browser already went away."""
        try:
            await self._emit(event)
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).debug("emit after disconnect dropped", exc_info=True)

    async def _ingest_partial_session(self, timeout: float) -> None:
        """Candidate left before Wrap-Up: still let the notebook learn from what was graded."""
        if self.on_wrap_up is None or self.scorer is None:
            return
        with contextlib.suppress(asyncio.TimeoutError):
            await self.wait_background_tasks(timeout=timeout)
        if self._scorecard_emitted or not self.scorer.evaluations:
            return
        self._scorecard_emitted = True
        scorecard = self.scorer.compile_final_scorecard().model_copy(update={"partial": True})
        try:
            user_turns = [m["content"] for m in self.history if m.get("role") == "user"]
            await self.on_wrap_up(scorecard, user_turns)
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("Partial-session memory ingestion failed")

    async def close(self, drain_timeout: float = 10.0) -> None:
        task = self._active_response_task
        if task and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._active_response_task = None
        # Let in-flight grades and the wrap-up hook finish; save a partial session if needed.
        await self._ingest_partial_session(timeout=drain_timeout)
        with contextlib.suppress(asyncio.TimeoutError):
            await self.wait_background_tasks(timeout=drain_timeout)
        for bg in list(self._bg_tasks):
            if not bg.done():
                bg.cancel()
        self._bg_tasks.clear()
        self.is_ai_speaking = False
        await self.stt.close()

    def _next_turn_id(self) -> int:
        self.current_turn_id += 1
        return self.current_turn_id

    def _spawn_bg_scorer(
        self,
        turn_id: int,
        answered_stage,
        answered_topic: str,
        question_asked: str,
        candidate_answer: str,
        emit_scorecard_after: bool,
    ) -> None:
        if self.scorer is None:
            return

        async def _run_scorer() -> None:
            assert self.scorer is not None
            evaluation = await self.scorer.evaluate_turn(
                turn_id=turn_id,
                stage=answered_stage,
                topic=answered_topic,
                question=question_asked,
                candidate_answer=candidate_answer,
            )
            if self.state_machine is not None:
                self.state_machine.record_scorer_evaluation(evaluation)
            await self._safe_emit(
                ScorerTurnEvaluatedEvent(evaluation=evaluation.model_dump()).model_dump()
            )
            if emit_scorecard_after and not self._scorecard_emitted:
                self._scorecard_emitted = True
                # Earlier answers may still be grading (slow LLM scorer): wait for them first.
                me = asyncio.current_task()
                others = [t for t in list(self._bg_tasks) if t is not me and not t.done()]
                if others:
                    with contextlib.suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(
                            asyncio.gather(*others, return_exceptions=True), timeout=15.0
                        )
                scorecard = self.scorer.compile_final_scorecard()
                await self._safe_emit(
                    InterviewScorecardEvent(scorecard=scorecard.model_dump()).model_dump()
                )
                await self._run_wrap_up_hook(scorecard)

        task = asyncio.create_task(_run_scorer())
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)

    async def _run_wrap_up_hook(self, scorecard: FinalScorecard) -> None:
        """Phase 4: let the Coaching Notebook learn from this session (never breaks the call)."""
        if self.on_wrap_up is None:
            return
        try:
            user_turns = [m["content"] for m in self.history if m.get("role") == "user"]
            entries = await self.on_wrap_up(scorecard, user_turns)
            await self._safe_emit(MemoryUpdatedEvent(entries=entries).model_dump())
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("Memory ingestion failed")

    async def _start_ai_response(self, turn_id: int, user_text: str) -> None:
        self.history.append({"role": "user", "content": user_text})
        self._active_spoken_clauses = []
        self._clause_end_seq = []

        if self.state_machine is not None:
            answered_stage = self.state_machine.stage
            answered_topic = self.state_machine.current_topic
            decision = self.state_machine.advance_after_candidate_turn(user_text)

            if hasattr(self.llm, "set_next_decision"):
                self.llm.set_next_decision(decision)

            await self._emit(
                StageChangedEvent(
                    stage=decision.stage.value,
                    topic=decision.topic,
                    question_index=decision.question_index,
                    total_questions=len(self.state_machine.plan.core_questions),
                    reason=decision.reason,
                ).model_dump()
            )

            # Fire Silent Scorer asynchronously — ZERO milliseconds added to voice TTFA!
            self._spawn_bg_scorer(
                turn_id=turn_id,
                answered_stage=answered_stage,
                answered_topic=answered_topic,
                question_asked=self._last_question_asked,
                candidate_answer=user_text,
                emit_scorecard_after=decision.should_emit_scorecard,
            )

        if hasattr(self.llm, "set_call_context"):
            async def _emit_telemetry(record) -> None:
                await self._emit(TelemetryLLMCallEvent(record=record.to_dict()).model_dump())

            self.llm.set_call_context(
                session_id=self.session_id,
                turn_id=turn_id,
                on_call_logged=_emit_telemetry,
            )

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
            clause_index = len(self._active_spoken_clauses)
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
                        clause=clause_index,
                    ).model_dump()
                )
                if len(self._clause_end_seq) <= clause_index:
                    self._clause_end_seq.append(audio_seq)
                else:
                    self._clause_end_seq[clause_index] = audio_seq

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
            # Record ONLY what the candidate could have heard before any interruption.
            # With playback marks from the browser that is the fully played clauses;
            # without them (bots, old clients) it is what was handed to the speaker.
            clauses = self._active_spoken_clauses
            if turn_id in self._cancelled_turn_ids and turn_id in self._played_seq:
                played = self._played_seq[turn_id]
                ends = self._clause_end_seq
                clauses = [c for i, c in enumerate(clauses) if i < len(ends) and ends[i] <= played]
            spoken_text = " ".join(clauses).strip()
            if spoken_text:
                self._last_question_asked = spoken_text
                self.history.append({"role": "assistant", "content": spoken_text})
            self._active_spoken_clauses = []
            if self.current_turn_id == turn_id:
                self.is_ai_speaking = False
