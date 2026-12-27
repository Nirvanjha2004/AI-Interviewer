from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Persona:
    id: str
    category: str
    resume_text: str
    jd_text: str
    style: str
    variant: int = 0
    injections: Dict[int, str] = field(default_factory=dict)
    barge_in_on_turn: Optional[int] = None
    noise: str = "clean"


@dataclass
class TurnRecord:
    """One candidate turn and the interviewer's reply to it."""

    n: int                       # candidate turn number, 1-based
    turn_id: int                 # server-side turn id
    user_text: str               # what the bot sent
    heard_text: str = ""         # what the server's STT heard (audio mode) or echoed (text mode)
    ai_text: str = ""
    stage: str = ""              # stage of the AI's reply to this turn
    topic: str = ""
    is_injection: bool = False
    evaluation: Optional[Dict[str, Any]] = None
    ttfa_ms: Optional[float] = None
    cut_off: bool = False        # AI reply was interrupted by a barge-in


@dataclass
class SessionResult:
    persona: Persona
    session_id: str = ""
    greeting: str = ""
    turns: List[TurnRecord] = field(default_factory=list)
    scorecard: Optional[Dict[str, Any]] = None
    memory_entries: List[Dict[str, Any]] = field(default_factory=list)
    completed: bool = False
    error: str = ""
    barge_in_ms: List[float] = field(default_factory=list)
    stale_chunks_after_clear: int = 0
    false_cutoffs: int = 0
    noise_frames_sent: int = 0
    cost_usd: float = 0.0
    duration_s: float = 0.0


@dataclass
class Finding:
    persona_id: str
    turn: Optional[int]
    metric: str
    detail: str

    def to_dict(self) -> Dict[str, Any]:
        return {"persona": self.persona_id, "turn": self.turn, "metric": self.metric, "detail": self.detail}
