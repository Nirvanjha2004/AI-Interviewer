from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app.agents.guardrails import detect_prompt_injection
from app.agents.schemas import CoreQuestion, InterviewPlan, InterviewStage, TurnEvaluation

VAGUE_MARKERS = ("i don't know", "not sure", "no idea", "just made it fast", "nothing much")


@dataclass(frozen=True)
class StageDecision:
    stage: InterviewStage
    topic: str
    question_index: int
    reason: str
    coaching_hint: str = ""
    rambling_detected: bool = False
    prompt_injection_detected: bool = False
    should_emit_scorecard: bool = False


class InterviewStateMachine:
    """Deterministic 4-room interview director: Intro -> Core Questions -> Follow-up -> Wrap-up."""

    def __init__(
        self,
        plan: InterviewPlan,
        max_followups_per_topic: int = 2,
        min_concrete_words: int = 12,
        rambling_word_limit: int = 150,
    ) -> None:
        self.plan = plan
        self.max_followups_per_topic = max_followups_per_topic
        self.min_concrete_words = min_concrete_words
        self.rambling_word_limit = rambling_word_limit

        self.stage: InterviewStage = InterviewStage.INTRO
        self.question_index: int = 0
        self.followups_on_current_topic: int = 0
        self.intro_turns: int = 0
        self.is_finished: bool = False

        self._latest_eval: Optional[TurnEvaluation] = None

    @property
    def current_question(self) -> Optional[CoreQuestion]:
        if 0 <= self.question_index < len(self.plan.core_questions):
            return self.plan.core_questions[self.question_index]
        return None

    @property
    def current_topic(self) -> str:
        if self.stage == InterviewStage.INTRO:
            return "Introduction"
        if self.stage == InterviewStage.WRAP_UP:
            return "Wrap-Up"
        q = self.current_question
        return q.topic if q else "Wrap-Up"

    def record_scorer_evaluation(self, evaluation: TurnEvaluation) -> None:
        """Store the Silent Scorer's latest background note for the next turn decision."""
        self._latest_eval = evaluation

    def _looks_vague_or_short(self, candidate_text: str) -> bool:
        words = candidate_text.strip().split()
        if len(words) < self.min_concrete_words:
            return True
        lower = candidate_text.lower()
        return any(marker in lower for marker in VAGUE_MARKERS)

    def _consume_scorer_hint(self) -> tuple[bool, str]:
        if self._latest_eval is None:
            return False, ""
        ev = self._latest_eval
        self._latest_eval = None
        wants_probe = bool(ev.needs_probe or ev.technical_depth <= 3)
        return wants_probe, ev.whisper_to_interviewer

    def advance_after_candidate_turn(self, candidate_text: str) -> StageDecision:
        """Decide which room we should be in for the Interviewer's next spoken reply (<1ms)."""
        word_count = len(candidate_text.strip().split())
        rambling = word_count > self.rambling_word_limit
        injection = detect_prompt_injection(candidate_text)
        scorer_wants_probe, scorer_hint = self._consume_scorer_hint()

        if self.stage == InterviewStage.INTRO:
            self.intro_turns += 1
            self.stage = InterviewStage.CORE_QUESTIONS
            self.question_index = 0
            self.followups_on_current_topic = 0
            return StageDecision(
                stage=self.stage,
                topic=self.current_topic,
                question_index=self.question_index,
                reason="intro_complete",
                coaching_hint=scorer_hint,
                rambling_detected=rambling,
                prompt_injection_detected=injection,
            )

        if self.stage in (InterviewStage.CORE_QUESTIONS, InterviewStage.FOLLOW_UP):
            vague = self._looks_vague_or_short(candidate_text)
            can_followup = self.followups_on_current_topic < self.max_followups_per_topic

            if (vague or scorer_wants_probe or injection) and can_followup:
                self.stage = InterviewStage.FOLLOW_UP
                self.followups_on_current_topic += 1
                reason = (
                    "prompt_injection_redirect"
                    if injection
                    else ("vague_or_short_answer" if vague else "scorer_requested_probe")
                )
                return StageDecision(
                    stage=self.stage,
                    topic=self.current_topic,
                    question_index=self.question_index,
                    reason=reason,
                    coaching_hint=scorer_hint,
                    rambling_detected=rambling,
                    prompt_injection_detected=injection,
                )

            # Advance to next core question, or move to WRAP_UP if all topics are done
            self.question_index += 1
            self.followups_on_current_topic = 0

            if self.question_index < len(self.plan.core_questions):
                self.stage = InterviewStage.CORE_QUESTIONS
                return StageDecision(
                    stage=self.stage,
                    topic=self.current_topic,
                    question_index=self.question_index,
                    reason="next_core_question",
                    coaching_hint=scorer_hint,
                    rambling_detected=rambling,
                    prompt_injection_detected=injection,
                )

            self.stage = InterviewStage.WRAP_UP
            return StageDecision(
                stage=self.stage,
                topic="Wrap-Up",
                question_index=self.question_index,
                reason="all_topics_covered",
                coaching_hint=scorer_hint,
                rambling_detected=rambling,
                prompt_injection_detected=injection,
                should_emit_scorecard=True,
            )

        # Already in WRAP_UP -> finish cleanly
        self.is_finished = True
        return StageDecision(
            stage=InterviewStage.WRAP_UP,
            topic="Wrap-Up",
            question_index=self.question_index,
            reason="interview_complete",
            coaching_hint=scorer_hint,
            rambling_detected=rambling,
            prompt_injection_detected=injection,
            should_emit_scorecard=True,
        )
