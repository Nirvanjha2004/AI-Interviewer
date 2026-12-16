from __future__ import annotations

import json

from app.voice.protocol import (
    AITextDeltaEvent,
    AudioChunkEvent,
    AudioClearEvent,
    ClientControlMessage,
    MetricsTurnEvent,
    STTFinalEvent,
    STTPartialEvent,
    VADStatusEvent,
    parse_client_message,
)


def test_parse_client_start_and_mute_messages():
    start = parse_client_message({"type": "client.start_session"})
    assert isinstance(start, ClientControlMessage)
    assert start.type == "client.start_session"

    mute = parse_client_message({"type": "client.mute", "muted": True})
    assert mute.type == "client.mute"
    assert mute.muted is True


def test_parse_client_text_fallback_message():
    msg = parse_client_message({"type": "client.text_input", "text": "Hello interviewer"})
    assert msg.type == "client.text_input"
    assert msg.text == "Hello interviewer"


def test_server_events_serialize_with_expected_types_and_turn_id():
    vad = VADStatusEvent(speaking=True).model_dump()
    assert vad == {"type": "vad.status", "speaking": True}

    partial = STTPartialEvent(turn_id=2, text="I scaled").model_dump()
    assert partial == {"type": "stt.partial", "turn_id": 2, "text": "I scaled"}

    final = STTFinalEvent(turn_id=2, text="I scaled Postgres.").model_dump()
    assert final == {"type": "stt.final", "turn_id": 2, "text": "I scaled Postgres."}

    delta = AITextDeltaEvent(turn_id=2, text="Nice! ").model_dump()
    assert delta == {"type": "ai.text_delta", "turn_id": 2, "text": "Nice! "}

    chunk = AudioChunkEvent(turn_id=2, seq=1, sample_rate=16000, pcm_b64="AAAA").model_dump()
    assert chunk["type"] == "audio.chunk"
    assert chunk["turn_id"] == 2
    assert chunk["seq"] == 1

    clear = AudioClearEvent(turn_id=2, reason="barge_in").model_dump()
    assert clear == {"type": "audio.clear", "turn_id": 2, "reason": "barge_in"}

    metrics = MetricsTurnEvent(
        turn_id=2,
        stt_ms=110.5,
        llm_ttft_ms=180.0,
        tts_ttfa_ms=95.5,
        ttfa_ms=386.0,
    ).model_dump()
    payload = json.loads(json.dumps(metrics))
    assert payload["type"] == "metrics.turn"
    assert payload["ttfa_ms"] == 386.0
