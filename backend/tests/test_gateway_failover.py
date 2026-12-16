from __future__ import annotations

import asyncio

import pytest

from app.gateway.cost_ledger import CostLedger
from app.gateway.providers.mock_llm import MockLLMProvider
from app.gateway.retry_policy import CircuitBreaker, RoleRetryPolicy
from app.gateway.router import LLMGateway


def _messages() -> list[dict[str, str]]:
    return [
        {"role": "system", "content": "You are a concise voice interviewer."},
        {"role": "user", "content": "I scaled our Redis cache cluster."},
    ]


@pytest.mark.asyncio
async def test_primary_success_streams_tokens_and_records_cost_ledger():
    ledger = CostLedger(":memory:")
    primary = MockLLMProvider(name="primary", model="mock-primary", reply_text="Great point. How did you handle eviction?")
    fallback = MockLLMProvider(name="fallback", model="mock-fallback", reply_text="Backup reply.")
    gw = LLMGateway(primary=primary, fallback=fallback, ledger=ledger)

    tokens = [
        t async for t in gw.stream_text(_messages(), role="interviewer", session_id="s1", turn_id=1)
    ]
    assert "".join(tokens) == "Great point. How did you handle eviction?"

    summary = ledger.get_session_summary("s1")
    assert summary["total_calls"] == 1
    assert summary["fallback_calls"] == 0
    assert summary["total_tokens_in"] > 0
    assert summary["total_tokens_out"] > 0
    assert summary["total_cost_usd"] > 0.0
    ledger.close()


@pytest.mark.asyncio
async def test_primary_503_switches_to_fallback_seamlessly():
    ledger = CostLedger(":memory:")
    primary = MockLLMProvider(
        name="primary",
        model="mock-primary",
        fail_status_code=503,
    )
    fallback = MockLLMProvider(
        name="fallback",
        model="mock-fallback",
        reply_text="Backup provider kept the call alive.",
    )
    gw = LLMGateway(
        primary=primary,
        fallback=fallback,
        ledger=ledger,
        policy_override=RoleRetryPolicy(
            role="interviewer",
            first_token_timeout_s=0.5,
            max_retries=1,
            base_backoff_s=0.01,
            max_retry_after_s=0.2,
        ),
    )

    tokens = [
        t async for t in gw.stream_text(_messages(), role="interviewer", session_id="s2", turn_id=1)
    ]
    assert "".join(tokens) == "Backup provider kept the call alive."

    recent = ledger.get_recent_calls("s2")
    assert len(recent) == 1
    assert recent[0]["provider"] == "fallback"
    assert recent[0]["fallback_used"] == 1
    assert recent[0]["retries"] >= 1
    ledger.close()


@pytest.mark.asyncio
async def test_primary_first_token_timeout_fails_over_to_backup():
    ledger = CostLedger(":memory:")
    primary = MockLLMProvider(
        name="primary",
        model="mock-primary",
        first_token_delay_s=0.6,  # Exceeds 0.15s voice timeout!
    )
    fallback = MockLLMProvider(
        name="fallback",
        model="mock-fallback",
        reply_text="Fast backup response.",
    )
    gw = LLMGateway(
        primary=primary,
        fallback=fallback,
        ledger=ledger,
        policy_override=RoleRetryPolicy(
            role="interviewer",
            first_token_timeout_s=0.15,
            max_retries=0,
            base_backoff_s=0.01,
            max_retry_after_s=0.2,
        ),
    )

    tokens = [
        t async for t in gw.stream_text(_messages(), role="interviewer", session_id="s3", turn_id=1)
    ]
    assert "".join(tokens) == "Fast backup response."
    assert ledger.get_session_summary("s3")["fallback_calls"] == 1
    ledger.close()


@pytest.mark.asyncio
async def test_primary_429_long_retry_after_jumps_straight_to_fallback():
    ledger = CostLedger(":memory:")
    primary = MockLLMProvider(
        name="primary",
        model="mock-primary",
        fail_status_code=429,
        retry_after_s=15.0,
    )
    fallback = MockLLMProvider(
        name="fallback",
        model="mock-fallback",
        reply_text="Immediate fallback on long 429.",
    )
    gw = LLMGateway(primary=primary, fallback=fallback, ledger=ledger)

    tokens = [
        t async for t in gw.stream_text(_messages(), role="interviewer", session_id="s4", turn_id=1)
    ]
    assert "".join(tokens) == "Immediate fallback on long 429."
    # Primary was only attempted once (did NOT sleep 15s or retry!)
    assert primary.call_count == 1
    assert fallback.call_count == 1
    ledger.close()


@pytest.mark.asyncio
async def test_mid_sentence_drop_continues_on_fallback_without_repeating():
    ledger = CostLedger(":memory:")
    primary = MockLLMProvider(
        name="primary",
        model="mock-primary",
        reply_text="First three words then crash here.",
        fail_after_tokens=3,
    )
    fallback = MockLLMProvider(
        name="fallback",
        model="mock-fallback",
        reply_text="continuing smoothly to the end.",
    )
    gw = LLMGateway(primary=primary, fallback=fallback, ledger=ledger)

    tokens = [
        t async for t in gw.stream_text(_messages(), role="interviewer", session_id="s5", turn_id=1)
    ]
    full = "".join(tokens)
    assert full.startswith("First three words")
    assert "continuing smoothly" in full
    assert full.count("First three words") == 1
    ledger.close()


@pytest.mark.asyncio
async def test_barge_in_cancellation_logs_partial_tokens_and_never_trips_circuit_breaker():
    ledger = CostLedger(":memory:")
    cb = CircuitBreaker(failure_threshold=2, cooldown_s=60.0)
    primary = MockLLMProvider(
        name="primary",
        model="mock-primary",
        reply_text="One two three four five six seven eight nine ten.",
        token_delay_s=0.04,
    )
    fallback = MockLLMProvider(name="fallback", model="mock-fallback", reply_text="Unused.")
    gw = LLMGateway(primary=primary, fallback=fallback, ledger=ledger, circuit_breaker=cb)

    collected: list[str] = []

    async def consume():
        async for tok in gw.stream_text(_messages(), role="interviewer", session_id="s6", turn_id=1):
            collected.append(tok)

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.09)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert len(collected) >= 1
    assert cb.failure_count("primary") == 0
    assert cb.is_open("primary") is False
    assert fallback.call_count == 0

    recent = ledger.get_recent_calls("s6")
    assert len(recent) == 1
    assert recent[0]["cancelled"] == 1
    assert recent[0]["tokens_out"] >= 1
    ledger.close()


@pytest.mark.asyncio
async def test_circuit_breaker_skips_dead_primary_on_fourth_turn():
    ledger = CostLedger(":memory:")
    cb = CircuitBreaker(failure_threshold=3, cooldown_s=60.0)
    primary = MockLLMProvider(name="primary", model="mock-primary", fail_status_code=503)
    fallback = MockLLMProvider(name="fallback", model="mock-fallback", reply_text="Fallback ok.")
    gw = LLMGateway(
        primary=primary,
        fallback=fallback,
        ledger=ledger,
        circuit_breaker=cb,
        policy_override=RoleRetryPolicy(
            role="interviewer",
            first_token_timeout_s=0.5,
            max_retries=0,
            base_backoff_s=0.01,
            max_retry_after_s=0.2,
        ),
    )

    for turn in range(1, 5):
        out = "".join(
            [t async for t in gw.stream_text(_messages(), role="interviewer", session_id="s7", turn_id=turn)]
        )
        assert out == "Fallback ok."

    # Calls 1..3 tried primary and failed (tripping circuit breaker); Call 4 skipped primary completely!
    assert primary.call_count == 3
    assert fallback.call_count == 4
    assert cb.is_open("primary") is True
    ledger.close()
