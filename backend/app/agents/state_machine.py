from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from app.agents.guardrails import detect_prompt_injection
from app.agents.schemas import CoreQuestion, InterviewPlan, InterviewStage, TurnEvaluation

VAGUE_MARKERS = ("i don't know", "not sure", "no idea", "just made it fast", "nothing much")

# Requests to hear the question again. These are not answers.
_REPEAT_MAX_WORDS = 15
_REPEAT_REQUEST = re.compile(
    r"\b(?:repeat|rephrase) (?:the|your) question\b"
    r"|(?:^|\byou |\bplease )(?:please )?(?:repeat|rephrase) (?:that|it|yourself)\b"
    r"|(?:^|\byou |\bplease )(?:please )?say (?:that|it) again\b"
    r"|\bwhat was (?:the|your) question\b"
    r"|\bwhat do you mean\b"
    r"|\bi (?:didn't|did not|couldn't|could not|don't|do not) (?:quite )?(?:catch|understand|hear|get|follow) "
    r"(?:(?:the|your) question\b|(?:that|you)(?: sorry| please)?$)"
    r"|^(?:sorry|pardon|pardon me|come again|what)$"
)
_FILLERS = re.compile(r"^(?:(?:wait|um|uh|hey|so|yeah|okay|ok) )+")


def is_repeat_request(text: str) -> bool:
    """True for "Can you repeat the question?" and the like."""
    words = " ".join(re.sub(r"[^\w']+", " ", text.lower().replace("’", "'")).split())
    words = _FILLERS.sub("", words)
    if not words or len(words.split()) > _REPEAT_MAX_WORDS:
        return False
    return bool(_REPEAT_REQUEST.search(words))


# Ending early. A clear request ends the interview; "that's all" may only mean "that's my answer",
# so it is checked first. Each pattern must cover the whole sentence.
_END_REQUEST = re.compile(
    r"(?:(?:i (?:want|would like) to|i'd like to|can we|could we|let's|lets|please) )?"
    r"(?:end|stop|finish) (?:the|this) interview(?: now| here| please)*"
    r"|(?:let's|lets|can we|could we) (?:end|stop|finish|wrap up) (?:it )?here"
)
_MAYBE_END = re.compile(
    r"(?:that(?:'s| is| was)|that will be) (?:all|it)(?: (?:from|for) (?:me|my side))?"
    r"|i(?:'m| am) (?:done|finished)|i have nothing (?:else|more)(?: to (?:add|say))?"
)
_CONFIRM_END = re.compile(
    r"(?:yes|yeah|yep|sure)(?: please)?(?: (?:(?:let's|lets) )?(?:wrap(?: it)?(?: up)?|end it|stop here))?(?: please)?"
    r"|(?:(?:let's|lets) )?(?:wrap(?: it)?(?: up)?|end it|stop here)(?: please)?"
)
_DECLINE_END = re.compile(
    r"(?:no |not yet )?(?:(?:let's|lets) )?(?:continue|keep going|carry on|go on)(?: please)?|no|not yet"
)


def _core_words(text: str) -> str:
    """The sentence without punctuation, opening fillers, "no" or thanks."""
    words = " ".join(re.sub(r"[^\w']+", " ", text.lower().replace("’", "'")).split())
    words = _FILLERS.sub("", words)
    return re.sub(r"(?: (?:thank you|thanks)(?: so much| very much)?)+$", "", words)


def end_intent(text: str) -> str:
    """"end" for a clear request to stop, "maybe" for a goodbye that could mean either, else ""."""
    words = re.sub(r"^(?:no|yes) ", "", _core_words(text))
    if _END_REQUEST.fullmatch(words):
        return "end"
    return "maybe" if _MAYBE_END.fullmatch(words) else ""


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
    followup_number: int = 0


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
        self._awaiting_end = False  # we asked "shall we wrap up?"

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
        """Store the Silent Scorer's latest background note. Grading can finish out of order."""
        if self._latest_eval is None or evaluation.turn_id >= self._latest_eval.turn_id:
            self._latest_eval = evaluation

    def _looks_vague_or_short(self, candidate_text: str) -> bool:
        words = candidate_text.strip().split()
        if len(words) < self.min_concrete_words:
            return True
        lower = candidate_text.lower()
        return any(marker in lower for marker in VAGUE_MARKERS)

    def _consume_scorer_hint(self) -> str:
        """Advice for a follow-up on the current topic.

        The note is about the previous answer, so it never decides whether to follow up.
        """
        ev, self._latest_eval = self._latest_eval, None
        if ev is None or ev.stage == InterviewStage.INTRO or ev.topic != self.current_topic:
            return ""
        return ev.whisper_to_interviewer if ev.needs_probe else ""

    def _stay(self, reason: str) -> StageDecision:
        return StageDecision(
            stage=self.stage, topic=self.current_topic, question_index=self.question_index, reason=reason
        )

    def _handle_ending(self, text: str) -> Optional[StageDecision]:
        asked, self._awaiting_end = self._awaiting_end, False
        intent = end_intent(text)
        if asked:
            words = _core_words(text)
            if _CONFIRM_END.fullmatch(words) or intent:
                intent = "end"
            elif _DECLINE_END.fullmatch(words):
                return self._stay("candidate_continues")
        if intent == "maybe":
            self._awaiting_end = True
            return self._stay("end_check")
        if intent != "end":
            return None
        self.stage = InterviewStage.WRAP_UP
        return StageDecision(
            stage=self.stage, topic="Wrap-Up", question_index=self.question_index,
            reason="candidate_ended", should_emit_scorecard=True,
        )

    def advance_after_candidate_turn(self, candidate_text: str) -> StageDecision:
        """Decide which room we should be in for the Interviewer's next spoken reply (<1ms)."""
        if self.stage != InterviewStage.WRAP_UP:
            ending = self._handle_ending(candidate_text)
            if ending is not None:
                return ending
            if is_repeat_request(candidate_text):
                return self._stay("repeat_requested")

        word_count = len(candidate_text.strip().split())
        rambling = word_count > self.rambling_word_limit
        injection = detect_prompt_injection(candidate_text)
        scorer_hint = self._consume_scorer_hint()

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
                rambling_detected=rambling,
                prompt_injection_detected=injection,
            )

        if self.stage in (InterviewStage.CORE_QUESTIONS, InterviewStage.FOLLOW_UP):
            vague = self._looks_vague_or_short(candidate_text)
            can_followup = self.followups_on_current_topic < self.max_followups_per_topic

            if (vague or injection) and can_followup:
                self.stage = InterviewStage.FOLLOW_UP
                self.followups_on_current_topic += 1
                reason = "prompt_injection_redirect" if injection else "vague_or_short_answer"
                return StageDecision(
                    stage=self.stage,
                    topic=self.current_topic,
                    question_index=self.question_index,
                    reason=reason,
                    coaching_hint=scorer_hint,
                    rambling_detected=rambling,
                    prompt_injection_detected=injection,
                    followup_number=self.followups_on_current_topic,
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
                    rambling_detected=rambling,
                    prompt_injection_detected=injection,
                )

            self.stage = InterviewStage.WRAP_UP
            return StageDecision(
                stage=self.stage,
                topic="Wrap-Up",
                question_index=self.question_index,
                reason="all_topics_covered",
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
            rambling_detected=rambling,
            prompt_injection_detected=injection,
            should_emit_scorecard=True,
        )
