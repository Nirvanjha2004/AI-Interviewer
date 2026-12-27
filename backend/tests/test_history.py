"""Batch 3: interview history. Finished interviews are saved per account and listed on 'My interviews'."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.agents.schemas import FinalScorecard
from app.history.store import HistoryStore
from app.main import create_app


def scorecard(score: float = 3.5) -> FinalScorecard:
    return FinalScorecard(
        role_title="Senior Backend Engineer", candidate_name="Alex", turns_evaluated=3,
        avg_technical_depth=score, avg_clarity=score, avg_role_alignment=score,
        overall_score=score, strengths=["Redis"], weak_areas=["Kafka"], recommendation="Hire",
    )


def test_store_saves_lists_newest_first_and_is_owner_scoped():
    store = HistoryStore(":memory:")
    store.save("usr_a", "s1", scorecard(2.0), ["hi", "answer one"])
    store.save("usr_a", "s2", scorecard(4.0), ["hi", "answer two"])
    store.save("usr_b", "s3", scorecard(5.0), [])

    items = store.list_for_user("usr_a")
    assert [i.session_id for i in items] == ["s2", "s1"]
    assert items[0].overall_score == 4.0 and items[0].role_title == "Senior Backend Engineer"

    full = store.get("usr_a", "s1")
    assert full.scorecard.weak_areas == ["Kafka"] and full.user_turns == ["hi", "answer one"]
    assert store.get("usr_b", "s1") is None  # someone else's interview

    assert store.delete("usr_b", "s1") is False
    assert store.delete("usr_a", "s1") is True
    assert [i.session_id for i in store.list_for_user("usr_a")] == ["s2"]
    assert store.delete_all_for_user("usr_a") == 1
    assert store.list_for_user("usr_a") == []
    assert len(store.list_for_user("usr_b")) == 1


def test_saving_the_same_session_twice_keeps_one_row():
    store = HistoryStore(":memory:")
    store.save("usr_a", "s1", scorecard(2.0), [])
    store.save("usr_a", "s1", scorecard(3.0), [])
    items = store.list_for_user("usr_a")
    assert len(items) == 1 and items[0].overall_score == 3.0


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app())


def login(client: TestClient, email: str) -> dict:
    res = client.post("/api/auth/signup", json={"email": email, "password": "longenough1"})
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_interviews_api_requires_login_and_scopes_by_user(client):
    assert client.get("/api/interviews").status_code == 401
    alex = login(client, "alex@example.com")
    sam = login(client, "sam@example.com")
    alex_id = client.get("/api/auth/me", headers=alex).json()["id"]
    client.app.state.history_store.save(alex_id, "sess-1", scorecard(4.2), ["hello"])

    listed = client.get("/api/interviews", headers=alex).json()["interviews"]
    assert [i["session_id"] for i in listed] == ["sess-1"]
    assert listed[0]["overall_score"] == 4.2
    assert client.get("/api/interviews", headers=sam).json()["interviews"] == []

    detail = client.get("/api/interviews/sess-1", headers=alex).json()
    assert detail["scorecard"]["recommendation"] == "Hire"
    assert client.get("/api/interviews/sess-1", headers=sam).status_code == 404

    assert client.delete("/api/interviews/sess-1", headers=sam).status_code == 404
    assert client.delete("/api/interviews/sess-1", headers=alex).status_code == 200
    assert client.get("/api/interviews", headers=alex).json()["interviews"] == []


def test_delete_everything_also_removes_interview_history(client):
    alex = login(client, "alex@example.com")
    alex_id = client.get("/api/auth/me", headers=alex).json()["id"]
    client.app.state.history_store.save(alex_id, "sess-1", scorecard(), [])
    client.delete("/api/memory", headers=alex)
    assert client.get("/api/interviews", headers=alex).json()["interviews"] == []
    export = client.get("/api/memory/export", headers=alex).json()
    assert export["interviews"] == []
