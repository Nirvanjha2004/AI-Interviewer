from __future__ import annotations

import numpy as np
from fastapi.testclient import TestClient

from app.main import app


def make_pcm(amplitude: float, duration_ms: int = 20, sample_rate: int = 16000) -> bytes:
    n = int(sample_rate * duration_ms / 1000)
    t = np.arange(n) / sample_rate
    return (amplitude * np.sin(2 * np.pi * 440.0 * t) * 32767).astype(np.int16).tobytes()


def test_health_endpoint_returns_ok():
    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert "providers" in body


def test_websocket_interview_text_and_audio_round_trip():
    client = TestClient(app)
    with client.websocket_connect("/ws/interview") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "session.ready"
        assert ready["sample_rate"] == 16000

        # Send a candidate turn and collect streaming AI text, PCM audio & TTFA metrics
        ws.send_json({"type": "client.text_input", "text": "I designed our payment webhook system."})

        seen_types: set[str] = set()
        for _ in range(80):
            ev = ws.receive_json()
            seen_types.add(ev["type"])
            if {"stt.final", "ai.text_delta", "audio.chunk", "metrics.turn"}.issubset(seen_types):
                break

        assert "stt.final" in seen_types
        assert "ai.text_delta" in seen_types
        assert "audio.chunk" in seen_types
        assert "metrics.turn" in seen_types
