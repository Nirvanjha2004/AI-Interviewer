"""Carrying on after a short pause continues the same answer instead of starting a new one."""

from __future__ import annotations

import asyncio

import pytest

from app.config import Settings
from app.agents.scorer import ScorerAgent
from app.agents.state_machine import InterviewStateMachine
from app.documents.briefing import build_interview_plan
from app.voice.key_terms import with_common_terms
from tests.test_unfinished_answers import answers, make_session, speak

FIRST, SECOND = "I used a singly linked list.", "And then I reversed it in place."


async def say_then_carry_on(session, pause_s: float = 0.0) -> None:
    await speak(session)
    await asyncio.sleep(pause_s)
    await speak(session)
    await asyncio.sleep(0.05)


def interview(*texts):
    session, events = make_session(*texts)
    plan = build_interview_plan("Alex Chen\n- Built a Redis cache in Python.", "Backend Engineer\nPython, Redis.")
    session.state_machine = InterviewStateMachine(plan)
    session.scorer = ScorerAgent(plan=plan)
    return session, events


async def test_carrying_on_before_the_reply_is_heard_keeps_one_answer():
    session, events = interview(FIRST, SECOND)
    await say_then_carry_on(session)
    assert answers(session) == [f"{FIRST} {SECOND}"]
    assert [e["turn_id"] for e in events if e["type"] == "stt.reopened"] == [1]
    assert [e["text"] for e in events if e["type"] == "stt.final"][-1] == f"{FIRST} {SECOND}"
    await session.close()


async def test_the_interview_does_not_move_on_twice_or_grade_half_an_answer():
    session, _ = interview(FIRST, SECOND)
    await say_then_carry_on(session)
    await session.wait_background_tasks()
    assert (session.state_machine.stage.value, session.state_machine.question_index) == ("core_questions", 0)
    assert [e.turn_id for e in session.scorer.evaluations] == [2]
    assert [m["role"] for m in session.history] == ["user", "assistant"]
    await session.close()


async def test_speaking_after_the_reply_has_been_heard_is_a_new_answer():
    session, events = interview(FIRST, SECOND)
    now = [0.0]
    session._clock = lambda: now[0]
    await speak(session)
    await session.wait_idle()
    now[0] += 3.0  # three seconds of the reply have played
    await speak(session)
    assert answers(session) == [FIRST, SECOND]
    assert not [e for e in events if e["type"] == "stt.reopened"]
    await session.close()


async def test_noise_after_an_answer_changes_nothing():
    session, events = interview(FIRST, "")
    await say_then_carry_on(session)
    assert answers(session) == [FIRST]
    assert [e for e in events if e["type"] == "stt.partial"][-1]["text"] == ""  # caption cleared
    await session.close()


async def test_a_typed_answer_is_not_merged_with_speech():
    session, _ = interview(SECOND)
    await session.handle_text_input(FIRST)
    await speak(session)
    await asyncio.sleep(0.05)
    assert answers(session) == [FIRST, SECOND]
    await session.close()


def test_common_interview_words_follow_the_terms_from_the_documents():
    terms = with_common_terms(["Redis"])
    assert terms[0] == "Redis"
    assert "singly linked list" in terms
    assert len(terms) <= 50 and len(set(terms)) == len(terms)


# ── the AI gives the candidate time to think ────────────────────────────────


def patient(*texts, wait_ms: int = 1200):
    session, events = make_session(*texts, wait_ms=wait_ms)
    session._turn_wait_s = wait_ms / 1000  # 600ms of it have passed when speech ends
    return session, events


async def test_the_ai_waits_before_answering_a_finished_sentence():
    session, events = patient(FIRST)
    await speak(session)
    await asyncio.sleep(0.2)
    assert answers(session) == []
    assert [e for e in events if e["type"] == "stt.partial"][-1]["text"] == FIRST  # still on screen
    await asyncio.sleep(0.7)
    assert answers(session) == [FIRST]
    await session.close()


async def test_carrying_on_during_the_wait_is_one_answer():
    session, events = patient(FIRST, SECOND)
    await speak(session)
    await asyncio.sleep(0.2)
    await speak(session)
    await asyncio.sleep(0.9)
    assert answers(session) == [f"{FIRST} {SECOND}"]
    assert not [e for e in events if e["type"] == "stt.reopened"]  # nothing had to be undone
    await session.close()


@pytest.mark.parametrize("text", ["Can you repeat the question?", "Sorry, what do you mean", "What is the team like?"])
async def test_a_question_to_the_interviewer_is_answered_at_once(text):
    session, _ = patient(text)
    await speak(session)
    assert answers(session) == [text]
    await session.close()


def test_the_wait_is_four_seconds_unless_changed():
    fields = Settings.model_fields
    assert (fields["turn_wait_ms"].default, fields["unfinished_wait_ms"].default) == (4000, 5000)


# ── "I'm done" ──────────────────────────────────────────────────────────────


async def test_done_sends_the_held_answer_without_waiting():
    session, _ = patient(FIRST, wait_ms=60_000)
    await speak(session)
    assert answers(session) == []
    await session.finish_turn()
    assert answers(session) == [FIRST]
    await asyncio.sleep(0.05)
    await session.finish_turn()  # a second press changes nothing
    assert answers(session) == [FIRST] and session.current_turn_id == 1
    await session.close()


async def test_done_pressed_before_the_silence_is_noticed():
    session, events = patient(FIRST, wait_ms=60_000)
    await speak(session, quiet_chunks=2)  # still counted as speaking
    await session.finish_turn()
    assert answers(session) == [FIRST]
    assert [e["speaking"] for e in events if e["type"] == "vad.status"] == [True, False]
    await session.close()


async def test_done_with_nothing_said_does_nothing():
    session, events = patient()
    await session.finish_turn()
    assert answers(session) == [] and events == []
    await session.close()


def test_the_browser_can_say_it_is_done():
    from app.voice.protocol import parse_client_message

    assert parse_client_message({"type": "client.finish_turn"}).type == "client.finish_turn"
