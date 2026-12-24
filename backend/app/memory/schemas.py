from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class MemoryCategory(str, Enum):
    WEAK_AREA = "weak_area"
    COMMUNICATION_HABIT = "communication_habit"
    VERIFIED_STRENGTH = "verified_strength"


class MemoryStatus(str, Enum):
    ACTIVE = "active"
    RESOLVED = "resolved"


class MemoryOp(str, Enum):
    ADD = "ADD"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    IGNORE = "IGNORE"


class MemoryItem(BaseModel):
    """One curated line in the candidate's coaching notebook."""

    id: str
    user_id: str
    category: MemoryCategory
    topic: str
    summary: str
    latest_score: Optional[float] = None
    times_observed: int = 1
    status: MemoryStatus = MemoryStatus.ACTIVE
    created_at: float = 0.0
    updated_at: float = 0.0
    source_session_id: str = ""


class Observation(BaseModel):
    """One atomic, evidence-backed finding pulled out of a finished session."""

    category: MemoryCategory
    topic: str
    summary: str
    score: Optional[float] = None
    # How many answers on this topic were graded this session, and how many scored >= 4/5.
    turns_observed: int = 1
    strong_turns: int = 0
    # Small talk / audio hiccups: never stored, always routed to IGNORE.
    is_noise: bool = False
    evidence: str = ""


class MemoryDecision(BaseModel):
    """Reconciler verdict for one observation (strict shape, also used for LLM JSON output)."""

    op: MemoryOp
    target_memory_id: Optional[str] = None
    reason: str = ""
    similarity: Optional[float] = None


class MemoryAuditEntry(BaseModel):
    """Human-readable record of one reconciler decision, shown in the Coaching Notebook UI."""

    id: int = 0
    user_id: str
    session_id: str
    op: MemoryOp
    memory_id: Optional[str] = None
    topic: str
    reason: str
    before_score: Optional[float] = None
    after_score: Optional[float] = None
    message: str = ""
    created_at: float = 0.0


class SessionMemoryResult(BaseModel):
    session_id: str
    audit: List[MemoryAuditEntry] = Field(default_factory=list)
