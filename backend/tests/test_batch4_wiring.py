"""Batch 4: backend wiring. Partial sessions still teach the notebook, the scorecard waits for every
grade, the memory judge's cost lands on the right session, and history keeps only what was heard."""

from __future__ import annotations

import asyncio
from typing import List

import pytest

from app.agents.schemas import FinalScorecard, InterviewStage, TurnEvaluation
from app.memory.reconciler import LLMMemoryJudge, Reconciler
from app.memory.schemas import MemoryCategory, Observation
from app.memory.store import MemoryStore
from app.voice.llm_base import MockStreamingLLM
from app.voice.protocol import parse_client_message
from app.voice.session import VoiceSession
from app.voice.stt_base import MockStreamingSTT
from app.voice.tts_base import MockStreamingTTS
from app.voice.vad import VoiceActivityDetector


class FakeScorer:
    """Grades each turn after a per-turn delay; the scorecard counts what it has graded."""

    def __init__(self, delays: dict[int, float] | None = None) -> None:
        self.delays = delays or {}
        self.evaluations: List[TurnEvaluation] = []

    async def evaluate_turn(self, turn_id, stage, topic, question, candidate_answer) -> TurnEvaluation:
        await asyncio.sleep(self.delays.get(turn_id, 0))
        ev = TurnEvaluation(
            turn_id=turn_id, stage=stage, topic=topic, technical_depth=3, clarity=3, role_alignment=3
        )
        self.evaluations.append(ev)
        return ev

    def compile_final_scorecard(self) -> FinalScorecard:
        return FinalScorecard(
            role_title="Backend", candidate_name="Alex", turns_evaluated=len(self.evaluations),
            avg_technical_depth=3, avg_clarity=3, avg_role_alignment=3, overall_score=3,
            recommendation="Hire", turn_evaluations=list(self.evaluations),
        )


def make_session(emitted: list, scorer=None, on_wrap_up=None, tts_delay: float = 0.0) -> VoiceSession:
    async def emit(event: dict) -> None:
        emitted.append(event)

    return VoiceSession(
        emit=emit,
        vad=VoiceActivityDetector(),
        stt=MockStreamingSTT(scripted_utterances=[]),
        llm=MockStreamingLLM(token_delay_s=0.0),
        tts=MockStreamingTTS(chunk_delay_s=tts_delay),
        scorer=scorer,
        on_wrap_up=on_wrap_up,
    )


def spawn(session: VoiceSession, turn_id: int, last: bool = False) -> None:
    session._spawn_bg_scorer(
        turn_id=turn_id, answered_stage=InterviewStage.CORE_QUESTIONS, answered_topic=f"t{turn_id}",
        question_asked="q", candidate_answer="a", emit_scorecard_after=last,
    )


# ── #6 scorecard race ─────────────────────────────────────────────────


async def test_final_scorecard_waits_for_slower_earlier_grades():
    emitted: list = []
    session = make_session(emitted, scorer=FakeScorer(delays={1: 0.3, 2: 0.0}))
    spawn(session, 1)
    spawn(session, 2, last=True)  # finishes first, but must not compile without turn 1
    await session.wait_background_tasks(timeout=2)

    card = next(e for e in emitted if e["type"] == "interview.scorecard")["scorecard"]
    assert card["turns_evaluated"] == 2
    assert sorted(t["turn_id"] for t in card["turn_evaluations"]) == [1, 2]


# ── #5 ingest on disconnect ───────────────────────────────────────────


async def test_disconnect_mid_interview_still_saves_a_partial_session():
    calls: list = []

    async def on_wrap_up(scorecard, user_turns):
        calls.append(scorecard)
        return []

    session = make_session([], scorer=FakeScorer(delays={2: 0.2}), on_wrap_up=on_wrap_up)
    spawn(session, 1)
    spawn(session, 2)  # still grading when the candidate leaves
    await asyncio.sleep(0.05)
    await session.close()

    assert len(calls) == 1
    assert calls[0].partial is True
    assert calls[0].turns_evaluated == 2  # close() waited for the in-flight grade


async def test_disconnect_does_not_ingest_twice_or_with_nothing_graded():
    calls: list = []

    async def on_wrap_up(scorecard, user_turns):
        calls.append(scorecard)
        return []

    finished = make_session([], scorer=FakeScorer(), on_wrap_up=on_wrap_up)
    spawn(finished, 1, last=True)
    await finished.wait_background_tasks(timeout=2)
    await finished.close()
    assert len(calls) == 1 and calls[0].partial is False

    empty = make_session([], scorer=FakeScorer(), on_wrap_up=on_wrap_up)
    await empty.close()
    assert len(calls) == 1


# ── #7 memory judge cost is attributed to the session ─────────────────


class RecordingGateway:
    def __init__(self) -> None:
        self.kwargs: list = []

    async def stream_text(self, messages, **kwargs):
        self.kwargs.append(kwargs)
        yield '{"op": "ADD", "reason": "new"}'


async def test_memory_judge_calls_carry_the_session_id():
    gateway = RecordingGateway()
    reconciler = Reconciler(MemoryStore(":memory:"), judge=LLMMemoryJudge(gateway))
    obs = Observation(category=MemoryCategory.WEAK_AREA, topic="Kafka", summary="Vague on partitions", score=2)
    await reconciler.reconcile("usr_1", "sess-42", [obs])

    assert gateway.kwargs and gateway.kwargs[0]["session_id"] == "sess-42"
    assert gateway.kwargs[0]["role"] == "memory"


# ── #8 playback marks: history keeps only what the candidate heard ────


def test_playback_mark_is_a_valid_client_message():
    msg = parse_client_message({"type": "client.playback_mark", "turn_id": 3, "seq": 41})
    assert msg.turn_id == 3 and msg.seq == 41


async def _speak_then_interrupt(session: VoiceSession, emitted: list, mark: bool) -> str:
    await session.handle_text_input("I built a payment retry service.")
    for _ in range(400):  # wait until the second sentence starts streaming
        if any(e["type"] == "audio.chunk" and e.get("clause") == 1 for e in emitted):
            break
        await asyncio.sleep(0.005)
    chunks = [e for e in emitted if e["type"] == "audio.chunk"]
    turn_id = chunks[0]["turn_id"]
    if mark:
        last_of_first = max(c["seq"] for c in chunks if c["clause"] == 0)
        session.handle_playback_mark(turn_id, last_of_first)
    await session.cancel_active_response()
    return [m for m in session.history if m["role"] == "assistant"][-1]["content"]


async def test_barge_in_history_keeps_only_heard_sentences():
    emitted: list = []
    session = make_session(emitted, tts_delay=0.001)
    heard = await _speak_then_interrupt(session, emitted, mark=True)
    assert heard == "Got it, that sounds like a solid project."
    assert session._last_question_asked == heard
    await session.close()


async def test_without_playback_marks_history_keeps_everything_sent():
    emitted: list = []
    session = make_session(emitted, tts_delay=0.001)
    sent = await _speak_then_interrupt(session, emitted, mark=False)
    assert sent.startswith("Got it, that sounds like a solid project. What was")
    await session.close()


@pytest.mark.parametrize("seq", [0])
async def test_marks_before_any_audio_mean_nothing_was_heard(seq):
    emitted: list = []
    session = make_session(emitted, tts_delay=0.001)
    await session.handle_text_input("Hello.")
    for _ in range(400):
        if any(e["type"] == "audio.chunk" for e in emitted):
            break
        await asyncio.sleep(0.005)
    turn_id = next(e for e in emitted if e["type"] == "audio.chunk")["turn_id"]
    session.handle_playback_mark(turn_id, seq)
    await session.cancel_active_response()
    assert not [m for m in session.history if m["role"] == "assistant"]
    await session.close()
