from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class InterviewStage(str, Enum):
    """The 4 predictable rooms of our Phase 2 Interview State Machine."""

    INTRO = "intro"
    CORE_QUESTIONS = "core_questions"
    FOLLOW_UP = "follow_up"
    WRAP_UP = "wrap_up"


class CoreQuestion(BaseModel):
    """One tailored interview question grounded in the candidate's Resume + JD."""

    topic: str
    question: str
    rubric_bullets: List[str] = Field(min_length=1)
    resume_anchor: Optional[str] = None


class InterviewPlan(BaseModel):
    """Compact Pre-Interview Prep Sheet generated once before the mic turns on."""

    plan_id: str
    role_title: str
    candidate_name: str = "Candidate"
    resume_highlights: List[str] = Field(default_factory=list)
    jd_skills: List[str] = Field(default_factory=list)
    core_questions: List[CoreQuestion] = Field(default_factory=list)
    resume_excerpt: str = ""
    jd_excerpt: str = ""
    # Technical words that speech-to-text should expect.
    key_terms: List[str] = Field(default_factory=list)
    # Phase 4: who is practising, and the returning-candidate briefing built from their memories.
    # Owner of the plan; "" means a guest (no coaching notebook is read or written).
    user_id: str = ""
    coaching_note: str = ""


class TurnEvaluation(BaseModel):
    """Structured rubric card produced asynchronously by the Silent Scorer Agent."""

    turn_id: int
    stage: InterviewStage
    topic: str
    technical_depth: int = Field(ge=1, le=5)
    clarity: int = Field(ge=1, le=5)
    role_alignment: int = Field(ge=1, le=5)
    evidence_from_resume: bool = False
    prompt_injection_detected: bool = False
    detected_weak_area: Optional[str] = None
    needs_probe: bool = False
    whisper_to_interviewer: str = ""

    @property
    def overall_score(self) -> float:
        return round((self.technical_depth + self.clarity + self.role_alignment) / 3.0, 2)


class FinalScorecard(BaseModel):
    """Final grounded summary report compiled at Wrap-Up."""

    role_title: str
    candidate_name: str
    turns_evaluated: int
    avg_technical_depth: float
    avg_clarity: float
    avg_role_alignment: float
    overall_score: float
    strengths: List[str] = Field(default_factory=list)
    weak_areas: List[str] = Field(default_factory=list)
    recommendation: str
    turn_evaluations: List[TurnEvaluation] = Field(default_factory=list)
    # True when the candidate left before Wrap-Up; built from the answers graded so far.
    partial: bool = False
