"""Phase 2 fixes: the scorer and the prep sheet match whole words, not parts of words."""

from __future__ import annotations

import pytest

from app.agents.interviewer import InterviewerAgent
from app.agents.schemas import InterviewStage
from app.agents.scorer import ScorerAgent
from app.agents.state_machine import InterviewStateMachine
from app.documents.briefing import build_interview_plan
from app.documents.parser import extract_document_text
from app.voice.session import VoiceSession
from app.voice.stt_base import MockStreamingSTT
from app.voice.tts_base import MockStreamingTTS
from app.voice.vad import VoiceActivityDetector
from tests.test_state_machine import _sample_plan


async def depth(answer: str) -> int:
    scorer = ScorerAgent(_sample_plan())
    ev = await scorer.evaluate_turn(1, InterviewStage.CORE_QUESTIONS, "Python", "", answer)
    return ev.technical_depth


async def test_letters_inside_ordinary_words_are_not_technical_signals():
    # "ms" in systems/items/problems, "ttl" in little/settled
    assert await depth(
        "I settled little problems in our systems with the teams and we sorted the items out well enough."
    ) == 2


async def test_metrics_spoken_as_words_count():
    """Speech-to-text often writes numbers as words."""
    assert await depth(
        "We cut it from nine hundred milliseconds to two hundred milliseconds after adding an index to the slow table."
    ) >= 4


@pytest.mark.parametrize(
    "answer",
    ["We cached the results and queued the retries so the database transactions stayed short and simple for all of our users.",
     "Caching and sharding with replicas, plus timeouts, kept the indexed queries fast for every single customer that we had."],
)
async def test_other_forms_of_a_signal_still_count(answer):
    assert await depth(answer) >= 4


def test_skills_are_whole_words():
    plan = build_interview_plan(
        "Alex\n- Built a chain reaction simulator that draws graphs, studied tax laws",
        "Backend Engineer\nWe react quickly. You know PostgreSQL.",
    )
    assert plan.jd_skills == ["PostgreSQL"]


def test_common_spellings_of_skills_are_still_found():
    plan = build_interview_plan(
        "Alex", "Engineer\nREDIS, a microservice, LLMs, WebSocket, Node.js, Postgres and React."
    )
    assert set(plan.jd_skills) <= {"Redis", "Microservices", "LLM", "WebSockets", "Node.js", "PostgreSQL", "React"}
    assert len(plan.jd_skills) == 6


@pytest.mark.parametrize(
    "resume, name",
    [("RESUME\nAlex Chen\nEngineer", "Alex Chen"), ("Curriculum Vitae\n\nPriya Sharma | Backend", "Priya Sharma"),
     ("Alex Chen - Backend Engineer", "Alex Chen")],
)
def test_a_heading_is_not_the_candidates_name(resume, name):
    assert build_interview_plan(resume, "Backend Engineer").candidate_name == name


@pytest.mark.parametrize(
    "jd, title",
    [("About the job\nWe are a fast growing company looking for people.\nSenior Backend Engineer\n", "Senior Backend Engineer"),
     ("Job Description:\nRole: Data Scientist\n", "Data Scientist"),
     ("We are hiring someone great to join our team this year.", "Software Engineer"),
     ("Senior Backend Engineer\nPython", "Senior Backend Engineer")],
)
def test_role_title_skips_headings_and_sentences(jd, title):
    assert build_interview_plan("Alex", jd).role_title == title


def test_a_scanned_resume_gets_a_helpful_message():
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.test_documents import _make_blank_pdf_bytes

    # Its own app: leaving `with` closes the app's databases, which other tests share.
    with TestClient(create_app()) as client:
        res = client.post(
            "/api/sessions/prepare",
            data={"jd_text": "Backend Engineer"},
            files={"resume_file": ("scan.pdf", _make_blank_pdf_bytes(), "application/pdf")},
        )
    assert res.status_code == 400
    assert "scan" in res.json()["detail"]


def test_a_broken_pdf_is_a_clear_error():
    with pytest.raises(ValueError, match="could not read"):
        extract_document_text(b"this is not a pdf", filename="cv.pdf")


async def test_goodbyes_after_the_wrap_up_are_not_graded():
    events: list[dict] = []

    async def emit(event: dict) -> None:
        events.append(event)

    plan = _sample_plan()
    scorer = ScorerAgent(plan)
    session = VoiceSession(
        emit=emit, vad=VoiceActivityDetector(), stt=MockStreamingSTT(),
        llm=InterviewerAgent(plan, token_delay_s=0), tts=MockStreamingTTS(chunk_delay_s=0),
        state_machine=InterviewStateMachine(plan=plan), scorer=scorer,
    )
    strong = "We added an index after reading the query plan and cut latency by 60 percent with a retry queue."
    for text in [strong] * 4 + ["Okay thank you.", "Bye."]:
        await session.handle_text_input(text)
        await session.wait_idle()
        await session.wait_background_tasks()
    assert len(scorer.evaluations) == 4
    assert len([e for e in events if e["type"] == "interview.scorecard"]) == 1
    await session.close()
