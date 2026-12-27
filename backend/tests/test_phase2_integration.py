from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.agents.interviewer import InterviewerAgent
from app.agents.schemas import InterviewStage
from app.agents.scorer import ScorerAgent
from app.agents.state_machine import InterviewStateMachine
from app.documents.briefing import build_interview_plan
from app.main import app
from app.voice.session import VoiceSession
from app.voice.stt_base import MockStreamingSTT
from app.voice.tts_base import MockStreamingTTS
from app.voice.vad import VoiceActivityDetector

SAMPLE_RESUME = (
    "Alex Chen - Senior Backend Engineer\n"
    "- Scaled PostgreSQL indexing and Redis caching to cut p95 latency by 60%.\n"
    "- Built Payment Retry Service in Python and FastAPI handling 10k req/min.\n"
)

SAMPLE_JD = (
    "Senior Backend Engineer\n"
    "Requirements:\n"
    "- Strong Python and FastAPI microservices.\n"
    "- Deep PostgreSQL and Redis performance tuning.\n"
)


def test_prepare_endpoint_accepts_resume_upload_and_returns_prep_sheet():
    client = TestClient(app)
    res = client.post(
        "/api/sessions/prepare",
        data={"jd_text": SAMPLE_JD},
        files={"resume_file": ("resume.txt", SAMPLE_RESUME.encode("utf-8"), "text/plain")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["plan_id"]
    assert body["candidate_name"] == "Alex Chen"
    assert len(body["core_questions"]) >= 3


@pytest.mark.slow
def test_websocket_full_multi_agent_interview_flow_with_scorecard():
    client = TestClient(app)
    prep = client.post(
        "/api/sessions/prepare",
        data={"resume_text": SAMPLE_RESUME, "jd_text": SAMPLE_JD},
    )
    assert prep.status_code == 200
    plan_id = prep.json()["plan_id"]

    with client.websocket_connect(f"/ws/interview?plan_id={plan_id}") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "session.ready"

        def drain_until(target_types: set[str], max_control_msgs: int = 80) -> list[dict]:
            collected: list[dict] = []
            seen: set[str] = set()
            control_count = 0
            while control_count < max_control_msgs:
                ev = ws.receive_json()
                collected.append(ev)
                seen.add(ev["type"])
                if ev["type"] != "audio.chunk":
                    control_count += 1
                if target_types.issubset(seen):
                    break
            return collected

        # Opening stage event + greeting
        opening = drain_until({"stage.changed", "ai.text_delta"})
        stage_ev = next(e for e in opening if e["type"] == "stage.changed")
        assert stage_ev["stage"] == "intro"

        # 1) Candidate intro -> advances to core_questions
        ws.send_json(
            {
                "type": "client.text_input",
                "text": "Hi, I am Alex, a backend engineer with five years of Python and database scaling experience.",
            }
        )
        turn1 = drain_until({"stage.changed", "scorer.turn_evaluated", "metrics.turn"})
        assert any(e["type"] == "stage.changed" and e["stage"] == "core_questions" for e in turn1)
        assert any(e["type"] == "scorer.turn_evaluated" for e in turn1)

        # 2) Deliberately vague answer -> enters follow_up!
        ws.send_json({"type": "client.text_input", "text": "Yeah I made Postgres fast."})
        turn2 = drain_until({"stage.changed", "scorer.turn_evaluated", "metrics.turn"})
        assert any(e["type"] == "stage.changed" and e["stage"] == "follow_up" for e in turn2)
        eval2 = next(e for e in turn2 if e["type"] == "scorer.turn_evaluated")
        assert eval2["evaluation"]["needs_probe"] is True

        # 3) Walk through remaining topics with strong concrete answers until wrap_up + scorecard
        strong_answer = (
            "We profiled queries with EXPLAIN ANALYZE and pg_stat_statements, added partial composite indexes "
            "with Redis TTL jitter and singleflight locks, cutting p95 latency by 60 percent under 10k req/min."
        )
        scorecard_event = None
        for _ in range(6):
            ws.send_json({"type": "client.text_input", "text": strong_answer})
            events = drain_until({"stage.changed", "metrics.turn"}, max_control_msgs=80)
            sc = next((e for e in events if e["type"] == "interview.scorecard"), None)
            if sc is not None:
                scorecard_event = sc
                break
            if any(e["type"] == "stage.changed" and e["stage"] == "wrap_up" for e in events):
                # Drain a couple more events in case scorecard arrives right after metrics.turn
                extra = drain_until({"interview.scorecard"}, max_control_msgs=40)
                scorecard_event = next((e for e in extra if e["type"] == "interview.scorecard"), None)
                break

        assert scorecard_event is not None
        assert scorecard_event["scorecard"]["turns_evaluated"] >= 3
        assert scorecard_event["scorecard"]["recommendation"]


class SlowScorerAgent(ScorerAgent):
    """Simulates a 350ms background LLM grading call to prove 0ms voice TTFA impact."""

    async def evaluate_turn(self, turn_id, stage, topic, question, candidate_answer):
        await asyncio.sleep(0.35)
        return await super().evaluate_turn(turn_id, stage, topic, question, candidate_answer)


@pytest.mark.asyncio
async def test_async_scorer_never_delays_voice_ttfa():
    emitted: list[dict] = []

    async def emit(ev: dict) -> None:
        emitted.append(ev)

    plan = build_interview_plan(SAMPLE_RESUME, SAMPLE_JD)
    sm = InterviewStateMachine(plan=plan)
    interviewer = InterviewerAgent(plan=plan, token_delay_s=0.0)
    slow_scorer = SlowScorerAgent(plan=plan)

    session = VoiceSession(
        emit=emit,
        vad=VoiceActivityDetector(),
        stt=MockStreamingSTT(),
        llm=interviewer,
        tts=MockStreamingTTS(chunk_delay_s=0.0),
        state_machine=sm,
        scorer=slow_scorer,
    )

    await session.handle_text_input("Hi I am Alex, excited to talk about Python and Postgres scaling.")
    await session.wait_idle(timeout=2.0)

    metrics = next(e for e in emitted if e["type"] == "metrics.turn")
    # Even though Scorer takes 350ms, voice TTFA must stay way under 150ms!
    assert metrics["ttfa_ms"] < 150.0

    # Wait for background scorer task to finish and verify it still delivered its evaluation!
    await session.wait_background_tasks(timeout=2.0)
    assert any(e["type"] == "scorer.turn_evaluated" for e in emitted)
    await session.close()
