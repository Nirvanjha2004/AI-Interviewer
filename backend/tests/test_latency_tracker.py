from __future__ import annotations

import pytest

from app.voice.latency_tracker import LatencyTracker


def test_records_four_stage_turn_breakdown_and_ttfa():
    clock = [10.000]
    tracker = LatencyTracker(clock=lambda: clock[0])

    tracker.mark_user_speech_ended(turn_id=1)  # t0 = 10.000s
    clock[0] = 10.120
    tracker.mark_stt_final(turn_id=1)          # t1 = 10.120s (+120ms)
    clock[0] = 10.310
    tracker.mark_llm_first_token(turn_id=1)    # t2 = 10.310s (+190ms)
    clock[0] = 10.425
    metrics = tracker.mark_tts_first_audio(turn_id=1)  # t3 = 10.425s (+115ms)

    assert metrics is not None
    assert metrics.turn_id == 1
    assert metrics.stt_ms == pytest.approx(120.0, abs=0.1)
    assert metrics.llm_ttft_ms == pytest.approx(190.0, abs=0.1)
    assert metrics.tts_ttfa_ms == pytest.approx(115.0, abs=0.1)
    assert metrics.ttfa_ms == pytest.approx(425.0, abs=0.1)


def test_first_audio_mark_is_idempotent_per_turn():
    clock = [1.0]
    tracker = LatencyTracker(clock=lambda: clock[0])

    tracker.mark_user_speech_ended(turn_id=3)
    clock[0] = 1.4
    first = tracker.mark_tts_first_audio(turn_id=3)
    clock[0] = 2.0
    second = tracker.mark_tts_first_audio(turn_id=3)

    assert first is not None
    assert first.ttfa_ms == pytest.approx(400.0, abs=0.1)
    assert second is None  # Later audio chunks for same turn don't overwrite TTFA


def test_computes_session_p50_and_p95_ttfa():
    clock = [0.0]
    tracker = LatencyTracker(clock=lambda: clock[0])

    for turn_id, delay_s in enumerate([0.30, 0.40, 0.45, 0.50, 0.90], start=1):
        tracker.mark_user_speech_ended(turn_id=turn_id)
        clock[0] += delay_s
        tracker.mark_tts_first_audio(turn_id=turn_id)

    summary = tracker.summary()
    assert summary["turns"] == 5
    assert summary["ttfa_p50_ms"] == pytest.approx(450.0, abs=1.0)
    assert summary["ttfa_p95_ms"] >= 800.0
