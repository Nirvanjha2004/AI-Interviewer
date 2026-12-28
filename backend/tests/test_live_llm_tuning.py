"""Problems found in the first interview with a real LLM."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.agents.interviewer import InterviewerAgent
from app.agents.state_machine import InterviewStateMachine, StageDecision, end_intent
from app.agents.schemas import InterviewStage
from app.config import Settings
from app.documents.briefing import build_interview_plan
from app.gateway.client_pool import HttpClientPool
from app.gateway.cost_ledger import CostLedger
from app.main import build_gateway, create_app

JD = "Backend Engineer\nRequirements: Python, Redis, Docker."
RESUME = "Alex Chen\n- Built a Payment Retry Service in Python.\n- Scaled Redis caching."


def config(**kw) -> Settings:
    return Settings(_env_file=None, llm_provider="mock", stt_provider="mock", tts_provider="mock",
                    ledger_db_path=":memory:", memory_db_path=":memory:", auth_db_path=":memory:",
                    history_db_path=":memory:", **kw)


def machine() -> InterviewStateMachine:
    sm = InterviewStateMachine(build_interview_plan(RESUME, JD))
    sm.advance_after_candidate_turn("Hi, I am Alex and I work on backend services.")
    return sm


def test_the_model_gets_longer_than_before_to_say_its_first_word():
    assert config().llm_voice_first_token_timeout_s == 2.5
    gateway = build_gateway(config(llm_voice_first_token_timeout_s=3.5), HttpClientPool(), CostLedger(":memory:"))
    assert gateway.policy("interviewer").first_token_timeout_s == 3.5
    assert gateway.policy("memory").first_token_timeout_s == 4.5


def test_the_interviewer_is_told_not_to_make_up_company_facts():
    agent = InterviewerAgent(build_interview_plan(RESUME, JD))
    prompt = agent._build_system_prompt(StageDecision(stage=InterviewStage.CORE_QUESTIONS, topic="Python", question_index=0, reason="x"))
    assert "Never invent facts about the company or team" in prompt
    assert "Requirements: Python, Redis, Docker." in prompt


@pytest.mark.parametrize("text", [
    "Let's end the interview.", "I want to stop the interview now.", "Can we end the interview here?",
    "Okay, let's stop here.", "Please finish the interview.",
])
def test_a_clear_request_ends_the_interview(text):
    sm = machine()
    decision = sm.advance_after_candidate_turn(text)
    assert (decision.reason, decision.stage.value, decision.should_emit_scorecard) == ("candidate_ended", "wrap_up", True)


@pytest.mark.parametrize("text", ["No, that is all from me. Thank you.", "That's all.", "I'm done, thanks."])
def test_an_unclear_goodbye_is_checked_first(text):
    decision = machine().advance_after_candidate_turn(text)
    assert (decision.reason, decision.should_emit_scorecard) == ("end_check", False)


@pytest.mark.parametrize("text", [
    "That is all we did on caching.", "That's all I remember about the index.",
    "We had to end the interview process early at my last company.",
    "The job would stop here and retry later.", "I'm done with the migration now.",
])
def test_ordinary_answers_do_not_end_anything(text):
    assert end_intent(text) == ""


@pytest.mark.parametrize("reply", ["Yes.", "Yes please, let's wrap up.", "Wrap up.", "That's all."])
def test_confirming_wraps_up(reply):
    sm = machine()
    sm.advance_after_candidate_turn("That's all from me.")
    assert sm.advance_after_candidate_turn(reply).reason == "candidate_ended"


@pytest.mark.parametrize("reply", ["No.", "Let's continue.", "No, keep going please."])
def test_declining_carries_on_with_the_same_question(reply):
    sm = machine()
    sm.advance_after_candidate_turn("That's all from me.")
    decision = sm.advance_after_candidate_turn(reply)
    assert (decision.reason, decision.question_index, sm.followups_on_current_topic) == ("candidate_continues", 0, 0)


def test_answering_instead_of_confirming_is_treated_as_an_answer():
    sm = machine()
    sm.advance_after_candidate_turn("That's all from me.")
    answer = "Actually one more thing, we cached the balances in Redis for sixty seconds to cut latency."
    assert sm.advance_after_candidate_turn(answer).reason == "next_core_question"


def events_until(ws, kind: str) -> list:
    events = []
    while True:
        events.append(ws.receive_json())
        if events[-1]["type"] == kind:
            return events


def test_ending_early_gives_a_scorecard_without_grading_the_goodbye():
    with TestClient(create_app(config())) as client:
        plan = client.post("/api/sessions/prepare", data={"jd_text": JD, "resume_text": RESUME}).json()
        with client.websocket_connect(f"/ws/interview?plan_id={plan['plan_id']}") as ws:
            ws.send_text(json.dumps({"type": "client.text_input", "text": "Hi, I am Alex and I work on backends."}))
            events_until(ws, "scorer.turn_evaluated")
            ws.send_text(json.dumps({"type": "client.text_input", "text": "Let's end the interview."}))
            events = events_until(ws, "interview.scorecard")
    assert events[-1]["scorecard"]["turns_evaluated"] == 1
    assert not [e for e in events if e["type"] == "scorer.turn_evaluated"]


def test_the_wrap_up_does_not_promise_next_steps():
    agent = InterviewerAgent(build_interview_plan(RESUME, JD))
    prompt = agent._build_system_prompt(StageDecision(stage=InterviewStage.WRAP_UP, topic="Wrap-Up", question_index=0, reason="x"))
    assert "practice interview: do not mention next steps" in prompt


# ── found by speaking to it ─────────────────────────────────────────────────

def test_a_goodbye_the_recogniser_slightly_misheard_is_still_understood():
    sm = machine()
    assert sm.advance_after_candidate_turn("That is all for me. Thank you.").reason == "end_check"
    assert sm.advance_after_candidate_turn("Yes. Let's wrap").reason == "candidate_ended"


def test_the_model_is_told_not_to_close_the_interview_by_itself():
    agent = InterviewerAgent(build_interview_plan(RESUME, JD))
    prompt = agent._build_system_prompt(StageDecision(stage=InterviewStage.FOLLOW_UP, topic="Python", question_index=0, reason="x"))
    assert "practice interview: do not mention next steps" in prompt
    assert "Do not end the interview unless the current stage is wrap_up" in prompt


async def test_a_call_that_hangs_up_mid_reply_does_not_raise():
    """Seen in the server log: the cost report was sent after the browser had gone."""
    from tests.test_batch4_wiring import make_session

    session = make_session([])

    class LLM:
        def set_call_context(self, session_id, turn_id, on_call_logged):
            self.hook = on_call_logged

        async def stream_reply(self, history):
            yield "Hello."

    session.llm = LLM()
    await session._start_ai_response(1, "hi")
    await session._active_response_task

    async def gone(event):
        raise RuntimeError("socket closed")

    class Record:
        def to_dict(self):
            return {}

    session._emit = gone
    await session.llm.hook(Record())  # must not raise
