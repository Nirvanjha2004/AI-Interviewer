"""Multi-page frontend: the interview page reloads its prep sheet from the server by id.

Plans used to live in a dict, so a page refresh or a server restart lost them.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.agents.schemas import InterviewPlan
from app.main import create_app
from app.plans.store import PlanStore

SAMPLE = {
    "jd_text": "Senior Backend Engineer. Python, FastAPI, PostgreSQL, Redis.",
    "resume_text": "Alex Chen. Built a payment service in Python and FastAPI with Redis caching.",
}


def plan(plan_id: str = "p1", user_id: str = "") -> InterviewPlan:
    return InterviewPlan(plan_id=plan_id, role_title="Backend Engineer", user_id=user_id)


def test_store_saves_and_loads_a_plan():
    store = PlanStore(":memory:")
    store.save(plan("p1", "usr_a"))
    loaded = store.get("p1")
    assert loaded is not None and loaded.role_title == "Backend Engineer" and loaded.user_id == "usr_a"
    assert store.get("missing") is None


def test_store_survives_a_restart(tmp_path):
    path = str(tmp_path / "plans.db")
    first = PlanStore(path)
    first.save(plan("p1"))
    first.close()
    assert PlanStore(path).get("p1") is not None


def test_old_plans_expire():
    clock = {"now": 1000.0}
    store = PlanStore(":memory:", ttl_s=60, clock=lambda: clock["now"])
    store.save(plan("p1"))
    clock["now"] += 61
    assert store.get("p1") is None


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app())


def signup(client: TestClient, email: str) -> dict:
    res = client.post("/api/auth/signup", json={"email": email, "password": "longenough1"})
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_a_guest_plan_can_be_reloaded_by_its_id(client):
    made = client.post("/api/sessions/prepare", data=SAMPLE).json()
    res = client.get(f"/api/sessions/{made['plan_id']}")
    assert res.status_code == 200
    assert res.json()["plan_id"] == made["plan_id"]
    assert res.json()["core_questions"] == made["core_questions"]


def test_an_unknown_plan_is_404(client):
    assert client.get("/api/sessions/nope").status_code == 404


def test_only_the_owner_can_reload_their_plan(client):
    owner = signup(client, "owner@example.com")
    other = signup(client, "other@example.com")
    made = client.post("/api/sessions/prepare", data=SAMPLE, headers=owner).json()

    assert client.get(f"/api/sessions/{made['plan_id']}", headers=owner).status_code == 200
    # Same answer as a missing plan, so the id's existence does not leak.
    assert client.get(f"/api/sessions/{made['plan_id']}", headers=other).status_code == 404
    assert client.get(f"/api/sessions/{made['plan_id']}").status_code == 404


def test_questions_can_be_reordered_and_removed(client):
    made = client.post("/api/sessions/prepare", data=SAMPLE).json()
    topics = [q["topic"] for q in made["core_questions"]]
    assert len(topics) >= 2
    order = list(range(len(topics)))[::-1][:-1]  # reversed, last one dropped

    res = client.patch(f"/api/sessions/{made['plan_id']}/questions", json={"question_order": order})
    assert res.status_code == 200
    assert [q["topic"] for q in res.json()["core_questions"]] == [topics[i] for i in order]
    # Saved: the interview page (and the socket) see the new order.
    again = client.get(f"/api/sessions/{made['plan_id']}").json()
    assert [q["topic"] for q in again["core_questions"]] == [topics[i] for i in order]


def test_question_order_is_checked(client):
    made = client.post("/api/sessions/prepare", data=SAMPLE).json()
    url = f"/api/sessions/{made['plan_id']}/questions"
    assert client.patch(url, json={"question_order": []}).status_code == 422
    assert client.patch(url, json={"question_order": [0, 0]}).status_code == 422
    assert client.patch(url, json={"question_order": [99]}).status_code == 400
    assert client.patch("/api/sessions/nope/questions", json={"question_order": [0]}).status_code == 404


def test_only_the_owner_can_reorder_questions(client):
    owner = signup(client, "owner@example.com")
    other = signup(client, "other@example.com")
    made = client.post("/api/sessions/prepare", data=SAMPLE, headers=owner).json()
    url = f"/api/sessions/{made['plan_id']}/questions"
    assert client.patch(url, json={"question_order": [0]}, headers=other).status_code == 404
    assert client.patch(url, json={"question_order": [0]}).status_code == 404
    assert client.patch(url, json={"question_order": [0]}, headers=owner).status_code == 200


def test_the_interview_socket_finds_a_plan_from_the_store(client):
    made = client.post("/api/sessions/prepare", data=SAMPLE).json()
    with client.websocket_connect(f"/ws/interview?plan_id={made['plan_id']}") as ws:
        assert ws.receive_json()["type"] == "session.ready"
        # A known plan makes the interviewer open with a greeting and the intro stage.
        seen = {ws.receive_json()["type"] for _ in range(4)}
        assert "stage.changed" in seen or "ai.text_delta" in seen
