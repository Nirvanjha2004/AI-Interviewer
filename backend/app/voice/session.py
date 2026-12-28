from __future__ import annotations

import asyncio
import base64
import contextlib
import copy
from dataclasses import dataclass
import logging
import time
import uuid
from collections import deque
from typing import TYPE_CHECKING, Awaitable, Callable, Deque, Dict, List, Optional, Set

from app.voice.interruption import is_interruption
from app.voice.latency_tracker import LatencyTracker
from app.voice.llm_base import SentenceChunker, StreamingLLM
from app.voice.playback import ReplyPlayback
from app.voice.protocol import (
    AITextDeltaEvent,
    AudioChunkEvent,
    AudioClearEvent,
    AudioPauseEvent,
    AudioResumeEvent,
    InterviewScorecardEvent,
    MemoryUpdatedEvent,
    MetricsTurnEvent,
    STTFinalEvent,
    STTPartialEvent,
    STTReopenedEvent,
    STTStatusEvent,
    STTWaitingEvent,
    ScorerTurnEvaluatedEvent,
    StageChangedEvent,
    TelemetryLLMCallEvent,
    VADStatusEvent,
)
from app.voice.stt_base import StreamingSTT
from app.voice.tts_base import StreamingTTS
from app.agents.state_machine import is_repeat_request
from app.voice.turn_end import looks_unfinished
from app.voice.vad import VADEventType, VoiceActivityDetector

if TYPE_CHECKING:
    from app.agents.schemas import FinalScorecard
    from app.agents.scorer import ScorerAgent
    from app.agents.state_machine import InterviewStateMachine

EventEmitter = Callable[[dict], Awaitable[None]]
# Phase 4: (scorecard, candidate_turns) -> memory audit entries (as dicts)
WrapUpHook = Callable[["FinalScorecard", List[str]], Awaitable[List[dict]]]


# Audio kept from before speech was noticed. A quiet speaker can take up to a second.
PREROLL_S = 1.0
# While the AI talks, keep only this much from before the VAD's window: the rest may be
# the AI's own voice from the speakers.
PREROLL_ONSET_CHUNKS = 5
# Speech over the last bit of a reply is an early answer ("Yes."), not a nod.
EARLY_ANSWER_S = 1.0
LLM_TROUBLE = "Sorry, I am having trouble on my side. Give me a moment and then say that again."
# After this long without the full transcript, tell the user we are still working on it.
STILL_LISTENING_AFTER_S = 2.0
# Shortest wait for the rest of a sentence. Audio that queued up while we waited for the
# transcript is read in this time, so speech in it is noticed.
MIN_HOLD_S = 0.3


# Speaking again before this much of the reply has played means they had not finished.
CONTINUE_WITHIN_S = 1.5


@dataclass
class OpenTurn:
    """What a spoken answer changed, so it can be undone if the candidate carries on."""

    turn_id: int
    text: str
    state: Optional[dict]
    spoken_question: str
    user_entry: Optional[dict] = None
    grading: Optional[asyncio.Task] = None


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
        clock: Callable[[], float] = time.monotonic,
        interrupt_decision_ms: int = 1300,
        unfinished_wait_ms: int = 2000,
        turn_wait_ms: int = 0,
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
        self.current_turn_id: int = 0

        self._active_response_task: Optional[asyncio.Task] = None
        self._clock = clock
        # The latest reply: what was sent to the browser and how much of it was played.
        self._reply: Optional[ReplyPlayback] = None
        self._cancelled_turn_ids: set[int] = set()
        # Mic audio heard while the VAD is still deciding. Sent to STT once speech is confirmed.
        # The chunk that confirms speech is sent directly, hence the -1.
        self._preroll: Deque[bytes] = deque(maxlen=round(PREROLL_S * 1000 / vad.chunk_ms) - 1)
        self._preroll_over_ai = vad.window_chunks - 1 + PREROLL_ONSET_CHUNKS
        self._stt_available: bool = True  # what the browser was last told
        # Voice was heard over the AI, but no words have proven a real interruption yet.
        self._undecided: bool = False
        self._any_word_interrupts: bool = False
        self._interrupt_decision_s = interrupt_decision_ms / 1000
        self._resume_timer: Optional[asyncio.Task] = None
        self._listening_turn_id: int = 0
        # The first part of an answer that stopped mid-sentence, waiting for the rest.
        self._held_text: str = ""
        self._hold_timer: Optional[asyncio.Task] = None
        self._unfinished_wait_s = unfinished_wait_ms / 1000
        self._turn_wait_s = turn_wait_ms / 1000
        self._bg_tasks: Set[asyncio.Task] = set()
        self._open_turn: Optional[OpenTurn] = None
        self._last_question_asked: str = ""
        self._scorecard_emitted: bool = False

    @property
    def is_ai_speaking(self) -> bool:
        """True while a reply is being generated OR its audio is still playing in the browser."""
        task = self._active_response_task
        if task is not None and not task.done():
            return True
        return self._reply is not None and self._reply.is_playing(self._clock())

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        if muted:
            self.vad.reset()
            self._preroll.clear()
            self._undecided = False  # if the reply is paused, the timer resumes it
            if self._held_text and self._hold_timer is None:
                self._start_hold_timer(MIN_HOLD_S)  # the rest will not come

    async def start_opening_greeting(self) -> None:
        """Emit the initial INTRO stage, then speak the greeting in the background.

        It runs as a normal reply task (turn 0), so the caller can keep reading the mic
        and the candidate can interrupt it.
        """
        if self.state_machine is not None:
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
        await self._emit(AITextDeltaEvent(turn_id=0, text=greeting).model_dump())
        self._reply = ReplyPlayback(turn_id=0)
        self._active_response_task = asyncio.create_task(
            self._speak_greeting(self._reply, greeting)
        )

    async def _speak_greeting(self, reply: ReplyPlayback, greeting: str) -> None:
        chunker = SentenceChunker()
        try:
            for clause in [*chunker.feed(greeting), *chunker.flush()]:
                await self._speak_clause(reply, clause)
        finally:
            self._save_heard_text(reply)

    async def handle_audio_chunk(self, pcm_bytes: bytes) -> None:
        """Process one incoming 20ms 16kHz mono PCM mic slice."""
        if self.muted or not pcm_bytes:
            return

        events = self.vad.process_chunk(pcm_bytes, ai_is_speaking=self.is_ai_speaking)

        if VADEventType.BARGE_IN in events:
            if self.stt.hears_real_words:
                await self._pause_until_decided()
            else:
                await self.cancel_active_response(reason="barge_in")

        if VADEventType.SPEECH_START in events:
            self._listening_turn_id = self.current_turn_id + 1
            self._stop_hold_timer()
            self.stt.start_turn()
            await self._emit(VADStatusEvent(speaking=True).model_dump())

        if not self.vad.is_speaking:
            if VADEventType.SPEECH_END not in events:
                self._preroll.append(pcm_bytes)
                while len(self._preroll) > self._preroll_over_ai and self.is_ai_speaking:
                    self._preroll.popleft()
        else:
            partial = None
            for chunk in (*self._preroll, pcm_bytes):
                partial = await self.stt.feed_audio(chunk) or partial
            self._preroll.clear()
            await self._report_stt_status()
            if partial:
                await self._emit(
                    STTPartialEvent(
                        turn_id=self._listening_turn_id, text=self._with_held(partial)
                    ).model_dump()
                )
                if self._undecided and self._takes_the_floor(partial):
                    await self._confirm_interruption()

        if VADEventType.SPEECH_END in events:
            await self._emit(VADStatusEvent(speaking=False).model_dump())
            turn_id = self.current_turn_id + 1
            self.latency.mark_user_speech_ended(
                turn_id, silence_ms=self.vad.end_of_turn_silence_ms
            )
            ended_at = time.monotonic()
            final_text = (await self._final_transcript()).strip()
            await self._report_stt_status()
            if self._undecided:
                if not self._takes_the_floor(final_text):
                    self._undecided = False
                    await self._resume_reply()
                    await self._emit(STTPartialEvent(turn_id=turn_id, text="").model_dump())
                    return
                await self._confirm_interruption()
            wait_s = self._wait_before_answering(final_text)
            quiet_s = self.vad.end_of_turn_silence_ms / 1000 + time.monotonic() - ended_at
            if wait_s > quiet_s and not self.is_ai_speaking:
                self._held_text = self._with_held(final_text)
                await self._emit(
                    STTPartialEvent(turn_id=turn_id, text=self._held_text).model_dump()
                )
                self._start_hold_timer(max(MIN_HOLD_S, wait_s - quiet_s))
                return
            await self._deliver_answer(final_text)

    def _wait_before_answering(self, last_part: str) -> float:
        """Total silence to allow before the AI takes its turn."""
        text = self._with_held(last_part)
        if not text or text.endswith("?") or is_repeat_request(last_part):
            return 0.0  # nothing was said, or they are waiting for us
        if looks_unfinished(last_part):
            return max(self._unfinished_wait_s, self._turn_wait_s)
        return self._turn_wait_s

    async def _deliver_answer(self, text: str, spoken: bool = True) -> None:
        """The candidate's turn is over: hand it, with any held first part, to the AI."""
        self._stop_hold_timer()
        text, self._held_text = self._with_held(text), ""
        turn_id = self._next_turn_id()
        self.latency.mark_stt_final(turn_id)
        if text:
            await self._emit(STTFinalEvent(turn_id=turn_id, text=text).model_dump())
            await self._start_ai_response(turn_id, text, spoken)

    def _with_held(self, text: str) -> str:
        return f"{self._held_text} {text}".strip()

    def _start_hold_timer(self, wait_s: float) -> None:
        self._stop_hold_timer()
        self._hold_timer = asyncio.create_task(self._deliver_after(wait_s))

    def _stop_hold_timer(self) -> None:
        if self._hold_timer is not None:
            self._hold_timer.cancel()
            self._hold_timer = None

    async def _deliver_after(self, wait_s: float) -> None:
        """Nothing followed the unfinished sentence, so answer what we have."""
        await asyncio.sleep(wait_s)
        while self.vad.hears_voice:  # they may be carrying on; speech start cancels this timer
            await asyncio.sleep(0.05)
        self._hold_timer = None  # from here on new speech must not cancel us
        try:
            await self._deliver_answer("")
        except Exception:  # noqa: BLE001 - usually the browser has gone away
            logging.getLogger(__name__).warning("Held answer was not delivered", exc_info=True)

    async def finish_turn(self) -> None:
        """The candidate pressed "I'm done": answer now instead of waiting out the silence."""
        if self.is_ai_speaking:
            return
        last_part = ""
        if self.vad.is_speaking:
            self.vad.reset()
            self._preroll.clear()
            await self._emit(VADStatusEvent(speaking=False).model_dump())
            self.latency.mark_user_speech_ended(self.current_turn_id + 1)
            last_part = (await self._final_transcript()).strip()
        if last_part or self._held_text:
            await self._deliver_answer(last_part)

    async def handle_text_input(self, text: str) -> None:
        """Allow typed/dev input through the exact same LLM -> Streaming TTS -> Barge-In pipe."""
        cleaned = text.strip()
        if not cleaned:
            return
        if self.is_ai_speaking:
            await self.cancel_active_response(reason="new_input")

        self.latency.mark_user_speech_ended(self.current_turn_id + 1)
        await self._deliver_answer(cleaned, spoken=False)

    async def _final_transcript(self) -> str:
        task = asyncio.create_task(self.stt.finalize())
        try:
            await asyncio.wait({task}, timeout=STILL_LISTENING_AFTER_S)
            if task.done() or self.is_ai_speaking:  # no message for a nod while the AI talks
                return await task
            await self._emit(STTWaitingEvent(waiting=True).model_dump())
            text = await task
            await self._emit(STTWaitingEvent(waiting=False).model_dump())
            return text
        finally:
            task.cancel()  # no effect if it is done

    async def _report_stt_status(self) -> None:
        if self.stt.available != self._stt_available:
            self._stt_available = self.stt.available
            await self._emit(STTStatusEvent(available=self._stt_available).model_dump())

    def _takes_the_floor(self, text: str) -> bool:
        """Is this a turn of its own, rather than a nod while the AI talks?"""
        if not text.strip():
            return False
        return self._any_word_interrupts or not self.is_ai_speaking or is_interruption(text)

    async def _pause_until_decided(self) -> None:
        """Go quiet at once, but keep the reply: only words turn this into an interruption."""
        reply = self._reply
        if reply is None:
            return
        now = self._clock()
        task = self._active_response_task
        generating = task is not None and not task.done()
        # People nod along to speech, not to silence or to a question that is almost over.
        self._any_word_interrupts = not reply.has_audio or (
            not generating and reply.remaining(now) < EARLY_ANSWER_S
        )
        self._undecided = True
        reply.pause(now)
        await self._emit(AudioPauseEvent(turn_id=reply.turn_id).model_dump())
        self._stop_resume_timer()
        self._resume_timer = asyncio.create_task(self._resume_after_timeout())

    async def _resume_after_timeout(self) -> None:
        """No words so far: carry on talking. Words that arrive later can still interrupt."""
        await asyncio.sleep(self._interrupt_decision_s)
        self._resume_timer = None
        await self._resume_reply()

    async def _resume_reply(self) -> None:
        self._stop_resume_timer()
        reply = self._reply
        if reply is not None and reply.is_paused and not reply.interrupted:
            reply.resume(self._clock())
            await self._safe_emit(AudioResumeEvent(turn_id=reply.turn_id).model_dump())

    async def _confirm_interruption(self) -> None:
        self._undecided = False
        if not self.is_ai_speaking:
            return
        turn, reply = self._open_turn, self._reply
        carrying_on = (
            turn is not None and reply is not None and reply.turn_id == turn.turn_id
            and reply.played_s(self._clock()) < CONTINUE_WITHIN_S
        )
        await self.cancel_active_response(reason="continued" if carrying_on else "barge_in")
        if carrying_on:
            await self._reopen_turn(turn, reply)

    async def _reopen_turn(self, turn: OpenTurn, reply: ReplyPlayback) -> None:
        """Take back the last answer: they were still giving it."""
        self._open_turn = None
        if turn.grading is not None:
            turn.grading.cancel()
        if self.scorer is not None:
            self.scorer.evaluations[:] = [e for e in self.scorer.evaluations if e.turn_id != turn.turn_id]
        dropped = (turn.user_entry, reply.history_entry)
        self.history = [m for m in self.history if not any(m is d for d in dropped)]
        reply.history_entry = None
        self._last_question_asked = reply.previous_question
        if hasattr(self.llm, "_last_question"):
            self.llm._last_question = turn.spoken_question
        self._held_text = turn.text
        await self._emit(STTReopenedEvent(turn_id=turn.turn_id).model_dump())
        if self.state_machine is not None and turn.state is not None:
            self.state_machine.__dict__.update(turn.state)
            await self._emit(
                StageChangedEvent(
                    stage=self.state_machine.stage.value,
                    topic=self.state_machine.current_topic,
                    question_index=self.state_machine.question_index,
                    total_questions=len(self.state_machine.plan.core_questions),
                    reason="answer_continued",
                ).model_dump()
            )
        await self._emit(STTPartialEvent(turn_id=turn.turn_id + 1, text=turn.text).model_dump())

    def _stop_resume_timer(self) -> None:
        if self._resume_timer is not None:
            self._resume_timer.cancel()
            self._resume_timer = None

    async def cancel_active_response(self, reason: str = "barge_in") -> None:
        """Stop LLM + TTS immediately and tell the browser to clear queued audio (<150ms)."""
        self._undecided = False
        self._stop_resume_timer()
        task = self._active_response_task
        generating = task is not None and not task.done()
        reply = self._reply
        # Once generation is done, the turn to silence is the one still playing.
        cancelled_turn_id = (
            reply.turn_id if reply is not None and not generating else self.current_turn_id
        )
        self._cancelled_turn_ids.add(cancelled_turn_id)
        if reply is not None and reply.turn_id == cancelled_turn_id and self.is_ai_speaking:
            reply.interrupted = True

        if task is not None and generating:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

        self._active_response_task = None
        if reply is not None and reply.interrupted:
            self._save_heard_text(reply)  # trims a reply that was already saved in full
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
        if self._reply is not None and self._reply.turn_id == turn_id and not self._reply.interrupted:
            self._reply.mark_played(seq, self._clock())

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
        self._stop_hold_timer()
        self._stop_resume_timer()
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
        grade: bool = True,
    ) -> Optional[asyncio.Task]:
        if self.scorer is None:
            return None

        async def _run_scorer() -> None:
            assert self.scorer is not None
            if grade:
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
        return task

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

    async def _start_ai_response(self, turn_id: int, user_text: str, spoken: bool = False) -> None:
        self.history.append({"role": "user", "content": user_text})
        turn = OpenTurn(
            turn_id=turn_id,
            text=user_text,
            state=copy.copy(self.state_machine.__dict__) if self.state_machine is not None else None,
            spoken_question=getattr(self.llm, "_last_question", ""),
            user_entry=self.history[-1],
        )
        self._open_turn = turn if spoken else None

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
            # Asking to hear it again, ending the interview or saying goodbye is not an answer.
            not_answers = ("repeat_requested", "interview_complete", "end_check", "candidate_continues")
            if decision.reason not in not_answers:
                turn.grading = self._spawn_bg_scorer(
                    turn_id=turn_id,
                    answered_stage=answered_stage,
                    answered_topic=answered_topic,
                    question_asked=self._last_question_asked,
                    candidate_answer=user_text,
                    emit_scorecard_after=decision.should_emit_scorecard,
                    grade=decision.reason != "candidate_ended",
                )
            if decision.should_emit_scorecard:
                self._open_turn = None  # the scorecard may already be on its way

        if hasattr(self.llm, "set_call_context"):
            async def _emit_telemetry(record) -> None:
                await self._safe_emit(TelemetryLLMCallEvent(record=record.to_dict()).model_dump())

            self.llm.set_call_context(
                session_id=self.session_id,
                turn_id=turn_id,
                on_call_logged=_emit_telemetry,
            )

        # Tracked from here on, so voice heard before the task starts finds the right turn.
        self._reply = ReplyPlayback(turn_id=turn_id, previous_question=self._last_question_asked)
        self._active_response_task = asyncio.create_task(self._run_ai_response(self._reply))

    async def _speak_clause(self, reply: ReplyPlayback, clause: str) -> None:
        turn_id = reply.turn_id
        if turn_id in self._cancelled_turn_ids:
            return
        clause_index = reply.start_clause(clause)
        try:
            await self._send_audio(reply, clause_index, clause)
        except Exception:  # noqa: BLE001 - without a voice the words are still on screen
            logging.getLogger(__name__).warning("Text-to-speech failed", exc_info=True)

    async def _send_audio(self, reply: ReplyPlayback, clause_index: int, clause: str) -> None:
        turn_id = reply.turn_id
        async for pcm in self.tts.stream_audio(clause):
            if turn_id in self._cancelled_turn_ids:
                return
            metrics = self.latency.mark_tts_first_audio(turn_id)
            if metrics is not None:
                await self._emit(
                    MetricsTurnEvent(
                        turn_id=metrics.turn_id,
                        stt_ms=metrics.stt_ms,
                        llm_ttft_ms=metrics.llm_ttft_ms,
                        tts_ttfa_ms=metrics.tts_ttfa_ms,
                        ttfa_ms=metrics.ttfa_ms,
                        perceived_ms=metrics.perceived_ms,
                    ).model_dump()
                )
            await self._emit(
                AudioChunkEvent(
                    turn_id=turn_id,
                    seq=reply.next_seq(),
                    sample_rate=self.tts.sample_rate,
                    pcm_b64=base64.b64encode(pcm).decode("ascii"),
                    clause=clause_index,
                ).model_dump()
            )
            duration_s = len(pcm) / 2 / self.tts.sample_rate  # 16-bit mono
            reply.add_chunk(clause_index, duration_s, self._clock())

    def _save_heard_text(self, reply: ReplyPlayback) -> None:
        """Keep history to what the candidate heard. Runs again if a saved reply is interrupted."""
        text = reply.heard_text()
        if text:
            if reply.history_entry is None:
                reply.history_entry = {"role": "assistant", "content": text}
                self.history.append(reply.history_entry)
            reply.history_entry["content"] = text
            self._last_question_asked = text
        elif reply.history_entry is not None:
            self.history = [m for m in self.history if m is not reply.history_entry]
            reply.history_entry = None
            self._last_question_asked = reply.previous_question

    async def _run_ai_response(self, reply: ReplyPlayback) -> None:
        turn_id = reply.turn_id
        chunker = SentenceChunker(min_comma_words=8)
        first_token_recorded = False
        said = ""
        try:
            async for token in self.llm.stream_reply(self.history):
                if turn_id in self._cancelled_turn_ids:
                    return
                if not first_token_recorded:
                    self.latency.mark_llm_first_token(turn_id)
                    first_token_recorded = True

                said += token
                await self._emit(AITextDeltaEvent(turn_id=turn_id, text=token).model_dump())

                for clause in chunker.feed(token):
                    await self._speak_clause(reply, clause)

            for tail in chunker.flush():
                await self._speak_clause(reply, tail)
        except Exception:  # noqa: BLE001 - never leave the candidate waiting in silence
            logging.getLogger(__name__).exception("The reply failed")
            if not said:
                await self._safe_emit(AITextDeltaEvent(turn_id=turn_id, text=LLM_TROUBLE).model_dump())
                await self._speak_clause(reply, LLM_TROUBLE)
        finally:
            self._save_heard_text(reply)
