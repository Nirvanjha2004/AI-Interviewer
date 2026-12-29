"""Phase 4 fixes: concurrent sessions, login guessing and hostile or broken input."""

from __future__ import annotations

import asyncio
import threading

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.agents.schemas import FinalScorecard, TurnEvaluation
from app.auth.store import AuthStore
from app.config import Settings
from app.main import LoginLimiter, create_app
from app.memory.service import MemoryService
from app.memory.store import MemoryStore


class SlowJudge:
    async def decide(self, observation, candidates, session_id=""):
        await asyncio.sleep(0.05)
        return None


def scorecard() -> FinalScorecard:
    ev = TurnEvaluation(turn_id=1, stage="core_questions", topic="Redis",
                        technical_depth=2, clarity=4, role_alignment=3)
    return FinalScorecard(
        role_title="r", candidate_name="c", turns_evaluated=1, avg_technical_depth=2, avg_clarity=4,
        avg_role_alignment=3, overall_score=3, recommendation="x", turn_evaluations=[ev],
        strengths=[], weak_areas=[],
    )


async def test_two_calls_ending_together_do_not_duplicate_a_memory():
    store = MemoryStore()
    memory = MemoryService(store, judge=SlowJudge())
    await asyncio.gather(memory.ingest_session("u", "s1", scorecard()), memory.ingest_session("u", "s2", scorecard()))
    assert [m.topic for m in store.list_memories("u")] == ["Redis"]


def client() -> TestClient:
    return TestClient(create_app(Settings(
        _env_file=None, ledger_db_path=":memory:", memory_db_path=":memory:",
        auth_db_path=":memory:", history_db_path=":memory:",
    )))


def login(c: TestClient, password: str, email: str = "a@b.co"):
    return c.post("/api/auth/login", json={"email": email, "password": password}).status_code


def test_password_guessing_is_slowed_down():
    with client() as c:
        for email in ("a@b.co", "z@b.co"):
            c.post("/api/auth/signup", json={"email": email, "password": "correct-horse"})
        assert [login(c, "wrong") for _ in range(5)] == [401] * 5
        assert login(c, "wrong") == 429
        assert login(c, "correct-horse", email=" A@B.co ") == 429  # same account, however typed
        assert login(c, "correct-horse", email="z@b.co") == 200  # others are not affected


def test_a_successful_login_resets_the_count_and_the_block_expires():
    now = [0.0]
    limiter = LoginLimiter(clock=lambda: now[0])
    for _ in range(4):
        limiter.failed("a")
    limiter.succeeded("a")
    for _ in range(5):
        assert limiter.blocked("a") is False
        limiter.failed("a")
    assert limiter.blocked("a") is True
    now[0] += 901
    assert limiter.blocked("a") is False


def test_password_hashing_does_not_run_on_the_audio_loop(monkeypatch):
    """scrypt takes tens of milliseconds, long enough to stutter every live call."""
    threads: dict[str, int] = {}
    real = AuthStore.authenticate

    def spy(self, email, password):
        threads["hash"] = threading.get_ident()
        return real(self, email, password)

    monkeypatch.setattr(AuthStore, "authenticate", spy)
    with client() as c:
        @c.app.get("/loop-thread")
        async def loop_thread():
            return threading.get_ident()

        login(c, "whatever")
        assert threads["hash"] != c.get("/loop-thread").json()


@pytest.mark.parametrize(
    "bad",
    ["not json", '{"type":"nope"}', "[1]", '{"type":"client.text_input","text":"' + "x" * 6000 + '"}'],
)
def test_a_bad_message_does_not_end_the_call(bad):
    with client() as c, c.websocket_connect("/ws/interview") as ws:
        ws.receive_json()
        ws.send_text(bad)
        ws.send_text('{"type":"client.text_input","text":"hi"}')
        assert ws.receive_json() == {"type": "stt.final", "turn_id": 1, "text": "hi"}


def test_only_our_own_website_may_open_a_call():
    with client() as c:
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/ws/interview", headers={"origin": "https://evil.example"}) as ws:
                ws.receive_json()
        for origin in ("http://localhost:3000", "http://127.0.0.1:3000"):
            with c.websocket_connect("/ws/interview", headers={"origin": origin}) as ws:
                assert ws.receive_json()["type"] == "session.ready"


def test_several_comma_separated_sites_may_open_a_call():
    app = create_app(Settings(
        _env_file=None, ledger_db_path=":memory:", memory_db_path=":memory:",
        auth_db_path=":memory:", history_db_path=":memory:",
        frontend_origin="https://callback.example.dev, https://callback.vercel.app/",
    ))
    with TestClient(app) as c:
        for origin in ("https://callback.example.dev", "https://callback.vercel.app"):
            with c.websocket_connect("/ws/interview", headers={"origin": origin}) as ws:
                assert ws.receive_json()["type"] == "session.ready"
            r = c.get("/health", headers={"origin": origin})
            assert r.headers.get("access-control-allow-origin") == origin
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/ws/interview", headers={"origin": "https://evil.example"}) as ws:
                ws.receive_json()


def test_an_oversized_resume_file_is_refused():
    with client() as c:
        res = c.post("/api/sessions/prepare", data={"jd_text": "Engineer"},
                     files={"resume_file": ("cv.txt", b"x" * (5 * 1024 * 1024 + 1), "text/plain")})
    assert res.status_code == 413
