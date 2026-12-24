from __future__ import annotations

import pytest

from fastapi.testclient import TestClient

from app.main import create_app


@pytest.mark.slow
def test_live_mid_interview_chaos_failover_and_telemetry_events():
    application = create_app()
    client = TestClient(application)

    prep = client.post(
        "/api/sessions/prepare",
        data={
            "resume_text": "Alex Chen\n- Scaled PostgreSQL and Redis caching in Python.",
            "jd_text": "Senior Backend Engineer\n- Python, PostgreSQL, Redis.",
        },
    )
    assert prep.status_code == 200
    plan_id = prep.json()["plan_id"]

    with client.websocket_connect(f"/ws/interview?plan_id={plan_id}") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "session.ready"
        session_id = ready["session_id"]

        def drain_until(target_types: set[str], max_control: int = 80) -> list[dict]:
            collected: list[dict] = []
            seen: set[str] = set()
            control = 0
            while control < max_control:
                ev = ws.receive_json()
                collected.append(ev)
                seen.add(ev["type"])
                if ev["type"] != "audio.chunk":
                    control += 1
                if target_types.issubset(seen):
                    break
            return collected

        # Drain opening greeting
        drain_until({"stage.changed", "ai.text_delta"})

        # Turn 1: Primary LLM handles turn normally
        ws.send_json(
            {
                "type": "client.text_input",
                "text": "Hi I am Alex, a backend engineer focused on Python and PostgreSQL.",
            }
        )
        turn1 = drain_until({"telemetry.llm_call", "metrics.turn"})
        t1_tel = next(e for e in turn1 if e["type"] == "telemetry.llm_call")
        assert t1_tel["record"]["provider"] == "primary"
        assert t1_tel["record"]["fallback_used"] is False
        assert t1_tel["record"]["cost_usd"] > 0

        # Chaos Test: knock out Primary LLM mid-interview!
        chaos = client.post("/api/gateway/chaos", json={"primary_outage": True})
        assert chaos.status_code == 200
        assert chaos.json()["primary_outage"] is True

        # Turn 2: Backup Fallback LLM takes over seamlessly without dropping the call!
        ws.send_json(
            {
                "type": "client.text_input",
                "text": "We used EXPLAIN ANALYZE and added partial indexes to cut p95 latency by 60 percent.",
            }
        )
        turn2 = drain_until({"telemetry.llm_call", "metrics.turn"})
        t2_tel = next(e for e in turn2 if e["type"] == "telemetry.llm_call")
        assert t2_tel["record"]["provider"] == "fallback"
        assert t2_tel["record"]["fallback_used"] is True

        # Restore primary
        restore = client.post("/api/gateway/chaos", json={"primary_outage": False})
        assert restore.status_code == 200

        # Verify /api/gateway/telemetry ledger summary
        tel_res = client.get(f"/api/gateway/telemetry?session_id={session_id}")
        assert tel_res.status_code == 200
        body = tel_res.json()
        assert body["summary"]["total_calls"] >= 2
        assert body["summary"]["fallback_calls"] >= 1
        assert body["summary"]["total_cost_usd"] > 0
        assert "health" in body
