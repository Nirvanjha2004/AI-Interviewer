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
        "client.playback_mark",
        "client.finish_turn",
    ]
    muted: Optional[bool] = None
    text: Optional[str] = None
    # client.playback_mark: the browser has finished playing audio chunk `seq` of `turn_id`
    turn_id: Optional[int] = None
    seq: Optional[int] = None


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


class STTReopenedEvent(BaseModel):
    """The candidate carried on: answer `turn_id` is open again, so drop its lines."""

    type: Literal["stt.reopened"] = "stt.reopened"
    turn_id: int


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


class STTStatusEvent(BaseModel):
    """Speech recognition went down or came back. The candidate can type in the meantime."""

    type: Literal["stt.status"] = "stt.status"
    available: bool


class STTWaitingEvent(BaseModel):
    """The transcript of the answer is late (True), or the wait is over (False)."""

    type: Literal["stt.waiting"] = "stt.waiting"
    waiting: bool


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
    # Index of the sentence/clause within the turn this chunk belongs to
    clause: int = 0


class AudioClearEvent(BaseModel):
    """Barge-In kill switch: tells the browser to clear buffered audio immediately."""

    type: Literal["audio.clear"] = "audio.clear"
    turn_id: int
    reason: str = "barge_in"


class AudioPauseEvent(BaseModel):
    """Someone made a sound over the AI: hold its audio while we find out if it is an interruption."""

    type: Literal["audio.pause"] = "audio.pause"
    turn_id: int


class AudioResumeEvent(BaseModel):
    """It was only a nod or noise: carry on from where the audio was paused."""

    type: Literal["audio.resume"] = "audio.resume"
    turn_id: int


class MetricsTurnEvent(BaseModel):
    """Per-turn speed stopwatch report (TTFA = Time To First Audio)."""

    type: Literal["metrics.turn"] = "metrics.turn"
    turn_id: int
    stt_ms: float = Field(ge=0.0)
    llm_ttft_ms: float = Field(ge=0.0)
    tts_ttfa_ms: float = Field(ge=0.0)
    ttfa_ms: float = Field(ge=0.0)
    # TTFA plus the end-of-turn silence the candidate already waited through
    perceived_ms: Optional[float] = Field(default=None, ge=0.0)


class StageChangedEvent(BaseModel):
    """Notifies the UI when the 4-room Interview State Machine transitions stages."""

    type: Literal["stage.changed"] = "stage.changed"
    stage: str
    topic: str
    question_index: int = 0
    total_questions: int = 0
    reason: str = ""


class ScorerTurnEvaluatedEvent(BaseModel):
    """Emitted asynchronously by the Silent Scorer Agent after grading a candidate turn."""

    type: Literal["scorer.turn_evaluated"] = "scorer.turn_evaluated"
    evaluation: dict


class InterviewScorecardEvent(BaseModel):
    """Final grounded Interview Report Card emitted at Wrap-Up."""

    type: Literal["interview.scorecard"] = "interview.scorecard"
    scorecard: dict


class TelemetryLLMCallEvent(BaseModel):
    """Per-call LLM Gateway telemetry: provider, TTFT, tokens, retries, fallback & USD cost."""

    type: Literal["telemetry.llm_call"] = "telemetry.llm_call"
    record: dict


class MemoryUpdatedEvent(BaseModel):
    """Phase 4: what the Coaching Notebook did (ADD/UPDATE/DELETE/IGNORE) after this session."""

    type: Literal["memory.updated"] = "memory.updated"
    entries: list[dict]


ServerEvent = Union[
    SessionReadyEvent,
    VADStatusEvent,
    STTReopenedEvent,
    STTPartialEvent,
    STTFinalEvent,
    STTStatusEvent,
    STTWaitingEvent,
    AITextDeltaEvent,
    AudioChunkEvent,
    AudioClearEvent,
    AudioPauseEvent,
    AudioResumeEvent,
    MetricsTurnEvent,
    StageChangedEvent,
    ScorerTurnEvaluatedEvent,
    InterviewScorecardEvent,
    TelemetryLLMCallEvent,
    MemoryUpdatedEvent,
]
