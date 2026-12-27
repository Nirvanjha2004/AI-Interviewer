"""Phase 2 fixes: repeating a question, stale grades, and private scorer notes."""

from __future__ import annotations

import pytest

from app.agents.interviewer import InterviewerAgent
from app.agents.schemas import InterviewStage, TurnEvaluation
from app.agents.scorer import ScorerAgent
from app.agents.state_machine import InterviewStateMachine, StageDecision, is_repeat_request
from app.voice.session import VoiceSession
from app.voice.stt_base import MockStreamingSTT
from app.voice.tts_base import MockStreamingTTS
from app.voice.vad import VoiceActivityDetector
from tests.test_state_machine import _sample_plan

INTRO = "Hi, I am Alex, a backend engineer with five years of Python and database experience."
STRONG = (
    "We added a composite index after reading the query plan, which cut p95 latency "
    "from nine hundred to two hundred milliseconds."
)


def grade(turn_id=2, topic="PostgreSQL", stage=InterviewStage.CORE_QUESTIONS, depth=2,
          whisper="Ask about EXPLAIN ANALYZE.") -> TurnEvaluation:
    return TurnEvaluation(
        turn_id=turn_id, stage=stage, topic=topic, technical_depth=depth, clarity=3,
        role_alignment=3, needs_probe=depth <= 3, whisper_to_interviewer=whisper,
    )


def machine() -> InterviewStateMachine:
    sm = InterviewStateMachine(plan=_sample_plan())
    sm.advance_after_candidate_turn(INTRO)
    return sm


# ── "can you repeat that?" ──────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    ["Can you please repeat the question?", "Wait, can you repeat that?", "Sorry, what do you mean?",
     "Could you say that again?", "Sorry?", "Pardon me.", "I didn't understand the question.",
     "Sorry, I didn't catch that.", "Could you rephrase it, please?", "What was the question again?",
     "Come again?"],
)
def test_requests_to_repeat_are_recognised(text):
    assert is_repeat_request(text) is True


@pytest.mark.parametrize(
    "text",
    ["", "I used Redis for caching.", "We had to repeat that job every night.", "I didn't get that job.",
     "Do you know what I mean?", "I don't understand Kafka very well.", "Sorry, I used Postgres.",
     "What do you mean is a fair question, but in our case the cache was cold so we warmed it "
     "up with a script before every single launch."],
)
def test_answers_are_not_mistaken_for_requests(text):
    assert is_repeat_request(text) is False


def test_asking_to_repeat_changes_nothing():
    sm = machine()
    for text in ("Can you repeat the question?", "Sorry, what do you mean?", "Come again?"):
        decision = sm.advance_after_candidate_turn(text)
        assert decision.reason == "repeat_requested"
        assert (decision.stage, decision.topic) == (InterviewStage.CORE_QUESTIONS, "PostgreSQL")
        assert sm.followups_on_current_topic == 0


def test_asking_to_repeat_during_the_intro_stays_in_the_intro():
    sm = InterviewStateMachine(plan=_sample_plan())
    assert sm.advance_after_candidate_turn("Sorry?").stage == InterviewStage.INTRO
    assert sm.intro_turns == 0


async def reply(agent: InterviewerAgent, decision: StageDecision) -> str:
    agent.set_next_decision(decision)
    return "".join([t async for t in agent.stream_reply([])]).strip()


async def test_the_interviewer_says_the_same_question_again():
    sm, agent = machine(), InterviewerAgent(_sample_plan(), token_delay_s=0)
    sm2 = InterviewStateMachine(plan=_sample_plan())
    asked = await reply(agent, sm2.advance_after_candidate_turn(INTRO))
    again = await reply(agent, sm.advance_after_candidate_turn("Can you repeat that?"))
    assert again == f"Sure. {asked}"
    assert await reply(agent, sm.advance_after_candidate_turn("Come again?")) == again  # no "Sure. Sure."


async def test_repeating_the_greeting_skips_the_hello():
    agent = InterviewerAgent(_sample_plan(), token_delay_s=0)
    agent.build_opening_greeting()
    sm = InterviewStateMachine(plan=_sample_plan())
    again = await reply(agent, sm.advance_after_candidate_turn("Sorry?"))
    assert again.startswith("Sure. To kick things off")
    assert "thanks for joining" not in again


async def test_a_request_to_repeat_is_not_graded():
    async def emit(event: dict) -> None: ...

    plan = _sample_plan()
    scorer = ScorerAgent(plan)
    session = VoiceSession(
        emit=emit, vad=VoiceActivityDetector(), stt=MockStreamingSTT(),
        llm=InterviewerAgent(plan, token_delay_s=0), tts=MockStreamingTTS(chunk_delay_s=0),
        state_machine=InterviewStateMachine(plan=plan), scorer=scorer,
    )
    await session.handle_text_input(INTRO)
    await session.wait_idle()
    await session.handle_text_input("Can you repeat the question?")
    await session.wait_idle()
    await session.wait_background_tasks()
    assert [e.stage for e in scorer.evaluations] == [InterviewStage.INTRO]
    await session.close()


# ── stale grades ────────────────────────────────────────────────────────


def test_a_low_grade_for_the_intro_does_not_cause_a_follow_up():
    sm = machine()
    sm.record_scorer_evaluation(grade(turn_id=1, topic="Introduction", stage=InterviewStage.INTRO))
    decision = sm.advance_after_candidate_turn(STRONG)
    assert (decision.stage, decision.topic) == (InterviewStage.CORE_QUESTIONS, "Redis")
    assert decision.coaching_hint == ""


def test_a_note_about_the_same_topic_shapes_the_follow_up():
    sm = machine()
    sm.advance_after_candidate_turn("I added some indexes.")
    sm.record_scorer_evaluation(grade())
    decision = sm.advance_after_candidate_turn("Just normal ones.")
    assert decision.coaching_hint == "Ask about EXPLAIN ANALYZE."


@pytest.mark.parametrize("note", [grade(topic="Redis"), grade(depth=5, whisper="Ready to advance.")])
def test_notes_about_another_topic_or_without_a_probe_are_dropped(note):
    sm = machine()
    sm.record_scorer_evaluation(note)
    assert sm.advance_after_candidate_turn("I added some indexes.").coaching_hint == ""


def test_an_older_grade_arriving_late_does_not_replace_a_newer_one():
    sm = machine()
    sm.record_scorer_evaluation(grade(turn_id=4, whisper="newer"))
    sm.record_scorer_evaluation(grade(turn_id=3, whisper="older"))
    assert sm.advance_after_candidate_turn("I added some indexes.").coaching_hint == "newer"


# ── private notes ───────────────────────────────────────────────────────


async def test_the_scorers_note_is_never_spoken():
    agent = InterviewerAgent(_sample_plan(), token_delay_s=0)
    decisions = [
        StageDecision(
            stage=InterviewStage.FOLLOW_UP, topic="PostgreSQL", question_index=0, reason="x",
            coaching_hint="Depth was 2/5; ask how they measured it.", followup_number=n,
        )
        for n in (1, 2)
    ]
    first, second = [await reply(agent, d) for d in decisions]
    assert "2/5" not in first + second
    assert first != second  # two follow-ups do not sound identical
