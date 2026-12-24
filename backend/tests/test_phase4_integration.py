from __future__ import annotations

import pytest

from typing import List, Optional

from fastapi.testclient import TestClient

from app.main import create_app

pytestmark = pytest.mark.slow

RESUME = (
    "Alex Chen - Backend Engineer\n"
    "- Built Redis caching and Kafka pipelines in Python handling 10k req/min.\n"
)
JD = "Senior Backend Engineer\n- Python, Redis, Kafka and rate limiting.\n"

STRONG = (
    "We profiled with EXPLAIN ANALYZE, added a token bucket rate limit with Redis TTL and retry backoff, "
    "cutting p95 latency by 60 percent at 10k req/min while handling timeout and partition failures."
)
WEAK = "Yeah I did it."


def run_interview(client: TestClient, user_id: str, answer: str) -> List[dict]:
    """Drive one full interview over the real websocket; return all memory.updated entries."""
    prep = client.post(
        "/api/sessions/prepare", data={"resume_text": RESUME, "jd_text": JD, "user_id": user_id}
    )
    assert prep.status_code == 200
    plan_id = prep.json()["plan_id"]

    with client.websocket_connect(f"/ws/interview?plan_id={plan_id}") as ws:
        assert ws.receive_json()["type"] == "session.ready"
        entries: Optional[List[dict]] = None
        sent = 0
        while entries is None and sent < 20:
            ws.send_json({"type": "client.text_input", "text": answer if sent else "Hi, I am Alex, a backend engineer."})
            sent += 1
            control = 0
            seen_metrics = seen_scorer = in_wrap_up = False
            while control < 200:
                ev = ws.receive_json()
                if ev["type"] != "audio.chunk":
                    control += 1
                if ev["type"] == "memory.updated":
                    entries = ev["entries"]
                seen_metrics |= ev["type"] == "metrics.turn"
                seen_scorer |= ev["type"] == "scorer.turn_evaluated"
                in_wrap_up |= ev["type"] == "stage.changed" and ev["stage"] == "wrap_up"
                if in_wrap_up:
                    if entries is not None:
                        break  # scorecard + memory update follow the final scorer run
                elif seen_metrics and seen_scorer:
                    break
        assert entries is not None, "interview never produced a memory.updated event"
        return entries


def test_three_sessions_over_real_websocket_add_update_delete():
    client = TestClient(create_app())
    user = "alex"

    # Session 1: weak answers -> notebook ADDs weak areas; no memories existed before
    assert client.get(f"/api/memory?user_id={user}").json()["memories"] == []
    s1 = run_interview(client, user, WEAK)
    assert any(e["op"] == "ADD" for e in s1)
    notebook = client.get(f"/api/memory?user_id={user}").json()
    weak = [m for m in notebook["memories"] if m["category"] == "weak_area"]
    assert weak and all(m["status"] == "active" for m in weak)
    topics_before = {m["topic"] for m in weak}

    # Session 2: the Prep Sheet now carries a coaching note about those weak topics
    prep = client.post(
        "/api/sessions/prepare", data={"resume_text": RESUME, "jd_text": JD, "user_id": user}
    ).json()
    assert prep["coaching_note"].startswith("Past-session context")
    assert prep["core_questions"][0]["topic"] in topics_before
    assert any(topic in prep["coaching_note"] for topic in topics_before)

    # A different user sees none of it
    other = client.post(
        "/api/sessions/prepare", data={"resume_text": RESUME, "jd_text": JD, "user_id": "sam"}
    ).json()
    assert other["coaching_note"] == ""

    # Sessions 2 + 3: strong answers -> UPDATE then DELETE (resolved), no duplicates
    s2 = run_interview(client, user, STRONG)
    assert any(e["op"] in ("UPDATE", "DELETE") for e in s2)
    run_interview(client, user, STRONG)
    final = client.get(f"/api/memory?user_id={user}").json()
    assert {m["topic"] for m in final["memories"] if m["category"] != "communication_habit"} >= topics_before
    assert len({m["id"] for m in final["memories"]}) == len(final["memories"])
    assert any(m["status"] == "resolved" for m in final["memories"])
    ops = {a["op"] for a in final["audit"]}
    assert {"ADD", "UPDATE", "DELETE"} <= ops


def test_memory_api_edit_and_delete_are_owner_scoped_and_audited():
    client = TestClient(create_app())
    run_interview(client, "alex", WEAK)
    mem = client.get("/api/memory?user_id=alex").json()["memories"][0]

    # another user cannot touch it
    assert client.delete(f"/api/memory/{mem['id']}?user_id=sam").status_code == 404
    assert client.patch(f"/api/memory/{mem['id']}?user_id=sam", json={"summary": "x"}).status_code == 404

    edited = client.patch(f"/api/memory/{mem['id']}?user_id=alex", json={"summary": "My own note"})
    assert edited.status_code == 200 and edited.json()["summary"] == "My own note"

    assert client.delete(f"/api/memory/{mem['id']}?user_id=alex").status_code == 200
    after = client.get("/api/memory?user_id=alex").json()
    assert mem["id"] not in {m["id"] for m in after["memories"]}
    assert any(a["session_id"] == "manual" and a["op"] == "DELETE" for a in after["audit"])
    assert client.delete(f"/api/memory/{mem['id']}?user_id=alex").status_code == 404
