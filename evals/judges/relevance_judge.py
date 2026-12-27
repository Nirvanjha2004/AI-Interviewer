from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List

from app.agents.words import word_pattern
from app.documents.briefing import KNOWN_SKILLS
from evals.models import Finding, SessionResult

MAX_FOLLOWUPS_PER_TOPIC = 2   # mirrors InterviewStateMachine default
MIN_CONCRETE_WORDS = 12
STAGE_ORDER = {"intro": 0, "core_questions": 1, "follow_up": 1, "wrap_up": 2}
_WORD_RE = re.compile(r"[a-z0-9\+#\.]{3,}")


@dataclass
class RelevanceOutcome:
    turn_scores: List[float] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)
    unneeded_followups: int = 0  # informational
    repeated_followups: int = 0  # informational

    @property
    def mean(self) -> float:
        return round(sum(self.turn_scores) / len(self.turn_scores), 2) if self.turn_scores else 5.0


def _tokens(text: str) -> set[str]:
    return set(_WORD_RE.findall(text.lower()))


_QUOTE_RE = re.compile(r"mentioned:\s*(.+?)\.\s", re.S)


def _anchor_quote(text: str) -> str:
    m = _QUOTE_RE.search(text + " ")
    return m.group(1).strip().lower() if m else ""


def _jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


# Wording of the scorer's private notes. The candidate must never hear it.
_PRIVATE_NOTE = re.compile(r"depth was \d/5|\(\d/5\)|ready to advance", re.I)


def spoken_notes(result: SessionResult) -> int:
    return sum(1 for turn in result.turns if _PRIVATE_NOTE.search(turn.ai_text))


def judge_relevance(result: SessionResult) -> RelevanceOutcome:
    """Score every interviewer reply 1-5 on rules a human reviewer would apply.

    - Grounded: names a topic / JD skill from this candidate's own interview.
    - Non-repetitive: no resume bullet quoted twice, no core topic asked twice.
    - Stage discipline: a vague answer gets a follow-up while follow-up budget remains,
      and the interview never moves backwards out of wrap-up.
    """
    out = RelevanceOutcome()
    persona = result.persona
    grounding = {t.topic.lower() for t in result.turns if t.topic and t.topic.lower() not in {"wrap-up", "introduction"}}
    jd_lower = persona.jd_text.lower()
    grounding |= {skill.lower() for skill in KNOWN_SKILLS if word_pattern(re.escape(skill)).search(jd_lower)}  # real skills only, not generic JD words
    previous_ai: List[set[str]] = [_tokens(result.greeting)]
    seen_quotes: set[str] = set()
    core_topics_asked: set[str] = set()
    followups_on_topic = 0
    last_topic = ""
    prev_stage = "intro"

    for turn in result.turns:
        answered_followups = followups_on_topic  # follow-ups already spent on the topic being answered
        words = len((turn.heard_text or turn.user_text).split())
        vague = words < MIN_CONCRETE_WORDS and not turn.is_injection
        score, notes = 5.0, []

        if turn.stage in ("core_questions", "follow_up", "wrap_up") and turn.ai_text:
            tokens = _tokens(turn.ai_text)
            lowered = turn.ai_text.lower()
            if turn.stage != "wrap_up" and not any(g in lowered for g in grounding):
                score -= 2.0
                notes.append("question not grounded in the JD / planned topics")
            quote = _anchor_quote(turn.ai_text)
            if turn.stage == "core_questions":
                if quote and quote in seen_quotes:
                    score -= 2.0
                    notes.append("two questions are anchored to the same resume bullet")
                elif turn.topic in core_topics_asked:
                    score -= 2.0
                    notes.append(f"core question on {turn.topic} asked twice")
                if quote:
                    seen_quotes.add(quote)
                core_topics_asked.add(turn.topic)
            elif turn.stage == "follow_up" and any(_jaccard(tokens, prev) >= 0.9 for prev in previous_ai):
                out.repeated_followups += 1  # informational: templated follow-up wording
            previous_ai.append(tokens)

        # vague answers must be probed (follow-up budget permitting) once past the intro
        if (
            turn.n > 1
            and prev_stage in ("core_questions", "follow_up")
            and vague
            and answered_followups < MAX_FOLLOWUPS_PER_TOPIC
            and turn.stage != "follow_up"
            and turn.stage != "wrap_up"
        ):
            score -= 2.5
            notes.append(f"vague answer ({words} words) was not probed")

        if STAGE_ORDER.get(prev_stage, 0) == 2 and STAGE_ORDER.get(turn.stage, 0) < 2:
            score -= 3.0
            notes.append(f"interview went backwards from wrap_up to {turn.stage}")

        # strong, concrete answers that still got a follow-up
        depth = (turn.evaluation or {}).get("technical_depth", 0)
        if turn.stage == "follow_up" and not vague and not turn.is_injection and depth >= 4:
            out.unneeded_followups += 1

        if turn.topic != last_topic:
            followups_on_topic, last_topic = 0, turn.topic
        if turn.stage == "follow_up":
            followups_on_topic += 1
        prev_stage = turn.stage or prev_stage

        if turn.stage != "intro":
            out.turn_scores.append(max(1.0, score))
        if notes:
            out.findings.append(Finding(persona.id, turn.n, "relevance", "; ".join(notes)))
    return out
