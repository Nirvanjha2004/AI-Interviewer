"""Phase 1 follow-up #8: Deepgram is told which technical words to expect."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.config import Settings
from app.documents.briefing import build_interview_plan
from app.voice.key_terms import MAX_KEY_TERMS, TECH_TERMS, find_key_terms
from app.voice.stt_base import DeepgramStreamingSTT

RESUME = """Priya Sharma - Backend Engineer
priya.sharma@example.com | +91 98765 43210 | 12 Park Street, Pune
- Built payment service at Acme Bank with Redis and Kafka
"""
JD = "Backend Engineer\nWe need FastAPI, PostgreSQL and Kubernetes."


def query(stt: DeepgramStreamingSTT) -> dict[str, list[str]]:
    return parse_qs(urlsplit(stt._url).query)


def test_terms_come_from_jd_first_and_then_the_resume():
    terms = find_key_terms(JD, RESUME)
    assert set(terms) == {"FastAPI", "PostgreSQL", "Postgres", "Kubernetes", "Redis", "Kafka"}
    assert set(terms[-2:]) == {"Redis", "Kafka"}


def test_only_known_technical_words_leave_the_resume():
    assert set(find_key_terms(RESUME)) <= set(TECH_TERMS)
    joined = " ".join(find_key_terms(RESUME)).lower()
    for private in ("priya", "sharma", "example", "98765", "pune", "acme"):
        assert private not in joined


@pytest.mark.parametrize(
    "text",
    ["I follow the laws and draws", "a chain reaction", "let us go and rest", "Spring 2024", "it was swift, no rust, a spark"],
)
def test_ordinary_words_are_not_mistaken_for_skills(text):
    assert find_key_terms(text) == []


@pytest.mark.parametrize(
    "text, term",
    [("used redis.", "Redis"), ("(C++)", "C++"), ("C#, .NET", "C#"), ("Node.js/React", "Node.js"),
     ("runs on k8s", "Kubernetes"), ("CI/CD", "CI/CD"), ("Apache Spark", "Spark")],
)
def test_common_spellings_are_found(text, term):
    assert term in find_key_terms(text)


def test_the_list_is_capped_and_has_no_repeats():
    terms = find_key_terms(" , ".join(TECH_TERMS), " , ".join(TECH_TERMS))
    assert len(terms) == MAX_KEY_TERMS == 50
    assert len(set(terms)) == len(terms)


def test_deepgram_gets_nova_3_and_every_term_intact():
    terms = ["Redis", "C++", "C#", "CI/CD", "System Design"]
    params = query(DeepgramStreamingSTT(api_key="x", key_terms=terms))
    assert params["model"] == ["nova-3"]
    assert params["keyterm"] == terms


def test_no_terms_means_no_keyterm_parameter():
    assert "keyterm" not in query(DeepgramStreamingSTT(api_key="x"))


def test_plan_finds_terms_beyond_the_shortened_excerpts():
    long_resume = RESUME + "x " * 1000 + "\n- Tuned Elasticsearch"
    assert "Elasticsearch" in build_interview_plan(long_resume, JD).key_terms


def test_the_interview_call_passes_the_plan_terms_to_deepgram(monkeypatch):
    seen: list[list[str]] = []

    def fake_build_stt(cfg, key_terms=()):
        seen.append(list(key_terms))
        return main.MockStreamingSTT()

    monkeypatch.setattr(main, "build_stt", fake_build_stt)
    with TestClient(main.create_app(Settings(_env_file=None, ledger_db_path=":memory:", memory_db_path=":memory:",
                                             auth_db_path=":memory:", history_db_path=":memory:"))) as client:
        plan = client.post("/api/sessions/prepare", data={"jd_text": JD, "resume_text": RESUME}).json()
        with client.websocket_connect(f"/ws/interview?plan_id={plan['plan_id']}") as ws:
            ws.receive_json()
        with client.websocket_connect("/ws/interview") as ws:
            ws.receive_json()
    assert "Redis" in seen[0] and "Kubernetes" in seen[0]
    assert seen[1] == []


def test_build_stt_hands_terms_to_deepgram():
    cfg = Settings(_env_file=None, stt_provider="deepgram", deepgram_api_key="x")
    assert query(main.build_stt(cfg, key_terms=["Kafka"]))["keyterm"][:2] == ["Kafka", "singly linked list"]
