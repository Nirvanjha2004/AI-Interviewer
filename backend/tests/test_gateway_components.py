from __future__ import annotations

import pytest

from app.gateway.client_pool import HttpClientPool
from app.gateway.cost_ledger import CostLedger, LLMCallRecord
from app.gateway.pricing import compute_cost_usd, estimate_tokens
from app.gateway.retry_policy import CircuitBreaker, policy_for_role


def test_pricing_computes_exact_usd_cost_and_estimates_tokens():
    # gpt-4o-mini: $0.15 / 1M input, $0.60 / 1M output
    cost = compute_cost_usd(model="gpt-4o-mini", tokens_in=1_000_000, tokens_out=1_000_000)
    assert cost == pytest.approx(0.75, abs=1e-6)

    small_cost = compute_cost_usd(model="gpt-4o-mini", tokens_in=500, tokens_out=100)
    assert small_cost == pytest.approx(0.000135, abs=1e-6)

    assert estimate_tokens("Hello world, this is a quick voice response.") >= 8
    assert estimate_tokens("") == 0


def test_cost_ledger_persists_records_to_sqlite_and_summarizes_session(tmp_path):
    db_file = tmp_path / "ledger.db"
    ledger = CostLedger(db_path=str(db_file))

    ledger.record_call(
        LLMCallRecord(
            session_id="sess-1",
            turn_id=1,
            agent_role="interviewer",
            provider="primary",
            model="gpt-4o-mini",
            ttft_ms=180.5,
            total_ms=420.0,
            tokens_in=400,
            tokens_out=60,
            retries=0,
            fallback_used=False,
            cancelled=False,
            cost_usd=0.000096,
        )
    )
    ledger.record_call(
        LLMCallRecord(
            session_id="sess-1",
            turn_id=2,
            agent_role="scorer",
            provider="fallback",
            model="llama-3.3-70b-versatile",
            ttft_ms=210.0,
            total_ms=510.0,
            tokens_in=600,
            tokens_out=120,
            retries=1,
            fallback_used=True,
            cancelled=False,
            cost_usd=0.000450,
        )
    )

    summary = ledger.get_session_summary("sess-1")
    assert summary["total_calls"] == 2
    assert summary["total_tokens_in"] == 1000
    assert summary["total_tokens_out"] == 180
    assert summary["fallback_calls"] == 1
    assert summary["total_cost_usd"] == pytest.approx(0.000546, abs=1e-6)
    assert "interviewer" in summary["cost_by_role"]
    assert "scorer" in summary["cost_by_role"]

    recent = ledger.get_recent_calls("sess-1")
    assert len(recent) == 2
    ledger.close()


def test_circuit_breaker_opens_after_three_failures_and_recovers_after_cooldown():
    now = [100.0]
    cb = CircuitBreaker(failure_threshold=3, cooldown_s=60.0, clock=lambda: now[0])

    assert cb.is_open("primary") is False
    cb.record_failure("primary")
    cb.record_failure("primary")
    assert cb.is_open("primary") is False

    # 3rd failure trips circuit open
    cb.record_failure("primary")
    assert cb.is_open("primary") is True

    # Still open 30s later
    now[0] += 30.0
    assert cb.is_open("primary") is True

    # After 60s cooldown, circuit closes automatically for half-open probe
    now[0] += 31.0
    assert cb.is_open("primary") is False

    # Success resets failure counter
    cb.record_success("primary")
    assert cb.failure_count("primary") == 0


def test_role_policies_give_interviewer_stricter_voice_budget_than_scorer():
    voice_policy = policy_for_role("interviewer")
    bg_policy = policy_for_role("scorer")

    assert voice_policy.first_token_timeout_s <= 1.5
    assert bg_policy.first_token_timeout_s > voice_policy.first_token_timeout_s
    assert voice_policy.should_retry_on_429(retry_after_s=15.0) is False  # Jump to fallback!
    assert voice_policy.should_retry_on_429(retry_after_s=0.1) is True


@pytest.mark.asyncio
async def test_http_client_pool_reuses_single_http2_client_and_closes_cleanly():
    pool = HttpClientPool(max_connections=50, max_keepalive_connections=20)
    c1 = pool.get_client()
    c2 = pool.get_client()
    assert c1 is c2
    assert c1.is_closed is False
    await pool.close()
    assert c1.is_closed is True
