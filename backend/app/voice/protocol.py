from __future__ import annotations

from typing import Literal, Optional, Union

from pydantic import BaseModel, Field


# ── Client -> Server Control Messages ────────────────────────────────────────


class ClientControlMessage(BaseModel):
    """Plain-English commands sent from the browser to our Voice Server."""

    type: Literal[
        "client.start_session",
        "client.stop_session",
        "client.mute",
        "client.text_input",
    ]
    muted: Optional[bool] = None
    text: Optional[str] = None


def parse_client_message(payload: dict) -> ClientControlMessage:
    return ClientControlMessage.model_validate(payload)


# ── Server -> Client Events ──────────────────────────────────────────────────


class SessionReadyEvent(BaseModel):
    type: Literal["session.ready"] = "session.ready"
    session_id: str
    sample_rate: int = 16000


class VADStatusEvent(BaseModel):
    """Tells the UI whether the server currently hears human speech."""

    type: Literal["vad.status"] = "vad.status"
    speaking: bool


class STTPartialEvent(BaseModel):
    """Live gray closed-captions while the candidate is still speaking."""

    type: Literal["stt.partial"] = "stt.partial"
    turn_id: int
    text: str


class STTFinalEvent(BaseModel):
    """Locked-in transcript once the candidate finishes a turn."""

    type: Literal["stt.final"] = "stt.final"
    turn_id: int
    text: str


class AITextDeltaEvent(BaseModel):
    """Streamed words from the AI Interviewer as it speaks."""

    type: Literal["ai.text_delta"] = "ai.text_delta"
    turn_id: int
    text: str


class AudioChunkEvent(BaseModel):
    """Tagged chunk of synthesized AI voice PCM audio (base64)."""

    type: Literal["audio.chunk"] = "audio.chunk"
    turn_id: int
    seq: int
    sample_rate: int = 16000
    pcm_b64: str


class AudioClearEvent(BaseModel):
    """Barge-In kill switch: tells the browser to clear buffered audio immediately."""

    type: Literal["audio.clear"] = "audio.clear"
    turn_id: int
    reason: str = "barge_in"


class MetricsTurnEvent(BaseModel):
    """Per-turn speed stopwatch report (TTFA = Time To First Audio)."""

    type: Literal["metrics.turn"] = "metrics.turn"
    turn_id: int
    stt_ms: float = Field(ge=0.0)
    llm_ttft_ms: float = Field(ge=0.0)
    tts_ttfa_ms: float = Field(ge=0.0)
    ttfa_ms: float = Field(ge=0.0)


ServerEvent = Union[
    SessionReadyEvent,
    VADStatusEvent,
    STTPartialEvent,
    STTFinalEvent,
    AITextDeltaEvent,
    AudioChunkEvent,
    AudioClearEvent,
    MetricsTurnEvent,
]
