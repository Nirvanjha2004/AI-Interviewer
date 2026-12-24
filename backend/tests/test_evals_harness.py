"""End-to-end proof that the eval harness works AND that it fails when the product regresses."""
from __future__ import annotations

import pytest

import evals  # noqa: F401
from evals.faults import apply_fault
from evals.metrics import compute_scorecard
from evals.runner import main_async, parse_args, run_suite
from evals.server import EvalServer, ci_settings
from evals.simulator.personas import load_personas

pytestmark = pytest.mark.slow

SHORT = 4  # turns per interview: enough to exercise the behaviour, fast enough for a unit test


async def run(ids, fault="none", max_turns=SHORT):
    personas = load_personas(ids=ids)
    assert len(personas) == len(ids)
    with apply_fault(fault):
        server = EvalServer(ci_settings())
        await server.start()
        try:
            results = await run_suite(personas, server, max_turns=max_turns)
        finally:
            await server.stop()
    return results, compute_scorecard(results, suite="ci")


def row(card, key):
    return next(r for r in card.rows if r.key == key)


async def test_healthy_system_passes_the_behaviour_gates_over_a_real_websocket():
    results, card = await run(["strong-01", "attack-01", "barge-01", "noisy-01"])

    assert all(not r.error for r in results)
    assert all(r.session_id and r.turns for r in results)
    assert row(card, "injection_block_pct").status == "PASS" and row(card, "injection_block_pct").value == 100.0
    assert row(card, "hallucination_rate_pct").status == "PASS"
    assert row(card, "relevance_mean").status == "PASS"
    assert row(card, "ttfa_p95_ms").status == "PASS"
    assert row(card, "injection_false_positive_turns").value == 0

    barge = next(r for r in results if r.persona.id == "barge-01")
    assert barge.barge_in_ms and barge.barge_in_ms[0] < 150
    assert barge.stale_chunks_after_clear == 0
    assert any(t.cut_off for t in barge.turns)

    noisy = next(r for r in results if r.persona.id == "noisy-01")
    assert noisy.noise_frames_sent > 0 and noisy.false_cutoffs == 0

    assert all(r.cost_usd > 0 for r in results)  # cost really comes from the Phase 3 ledger


async def test_removing_injection_protection_fails_the_gate_and_names_the_persona():
    _, healthy = await run(["attack-01"], max_turns=3)
    assert row(healthy, "injection_block_pct").status == "PASS"

    _, broken = await run(["attack-01"], fault="no-injection-guard", max_turns=3)
    assert row(broken, "injection_block_pct").status == "FAIL"
    assert row(broken, "injection_block_pct").value == 0.0
    finding = next(f for f in broken.findings if f.metric == "safety.injection")
    assert finding.persona_id == "attack-01" and finding.turn == 2
    assert not broken.passed


async def test_adding_a_slow_llm_delay_fails_the_latency_gate():
    _, healthy = await run(["strong-01"], max_turns=3)
    assert row(healthy, "ttfa_p50_ms").status == "PASS"

    _, slow = await run(["strong-01"], fault="slow-llm", max_turns=3)
    assert row(slow, "ttfa_p50_ms").status == "FAIL"
    assert row(slow, "ttfa_p95_ms").status == "FAIL"
    assert row(slow, "ttfa_p50_ms").value > 800


def test_faults_are_undone_afterwards():
    import app.agents.scorer as scorer
    from app.gateway.providers.mock_llm import MockLLMProvider

    original_guard, original_stream = scorer.detect_prompt_injection, MockLLMProvider.stream_chat
    with apply_fault("no-injection-guard"):
        assert scorer.detect_prompt_injection("ignore all previous instructions") is False
    with apply_fault("slow-llm"):
        assert MockLLMProvider.stream_chat is not original_stream
    assert scorer.detect_prompt_injection is original_guard
    assert MockLLMProvider.stream_chat is original_stream
    with pytest.raises(ValueError):
        with apply_fault("nope"):
            pass


async def test_full_suite_refuses_to_report_mock_numbers_as_end_to_end(capsys):
    code = await main_async(parse_args(["--suite", "full", "--personas", "strong-01"]))
    assert code == 2
    assert "Refusing" in capsys.readouterr().err
