from __future__ import annotations

import re
from collections import OrderedDict
from typing import Dict, List, Sequence

from app.agents.schemas import InterviewStage, TurnEvaluation
from app.memory.schemas import MemoryCategory, Observation

# Things candidates say that are never worth remembering (pets, audio trouble, filler).
NOISE_PATTERNS = (
    r"\bmy (dog|cat|kid|kids|baby|roommate|neighbou?r)\b",
    r"\bcan you hear me\b",
    r"\b(sorry|apologi[sz]e)[, ]+.{0,30}\b(noise|barked|interrupt|connection|mic)\b",
    r"\b(bad|poor) (connection|signal|audio)\b",
    r"\bcould you (please )?repeat\b",
    r"\bsay that again\b",
)
_NOISE_RE = re.compile("|".join(NOISE_PATTERNS), re.IGNORECASE)

STRONG_SCORE = 4
LOW_CLARITY_AVG = 2.5


def extract_observations(
    evaluations: Sequence[TurnEvaluation],
    user_turns: Sequence[str] = (),
) -> List[Observation]:
    """Turn a finished session (Scorer cards + what the candidate said) into atomic observations.

    - One technical observation per graded topic (weak area or verified strength).
    - One communication-habit observation when clarity is consistently low.
    - One noise observation per small-talk / audio-hiccup remark, so the Reconciler can
      visibly IGNORE it instead of it silently vanishing.
    """
    by_topic: "OrderedDict[str, List[TurnEvaluation]]" = OrderedDict()
    graded: List[TurnEvaluation] = []
    for ev in evaluations:
        # Intro chatter and prompt-injection attempts say nothing about real skill.
        if ev.stage == InterviewStage.INTRO or ev.prompt_injection_detected:
            continue
        graded.append(ev)
        by_topic.setdefault(ev.topic, []).append(ev)

    observations: List[Observation] = []

    for topic, evs in by_topic.items():
        depths = [e.technical_depth for e in evs]
        avg = round(sum(depths) / len(depths), 1)
        strong_turns = sum(1 for d in depths if d >= STRONG_SCORE)
        all_strong = strong_turns == len(depths) and avg >= STRONG_SCORE

        if all_strong:
            observations.append(
                Observation(
                    category=MemoryCategory.VERIFIED_STRENGTH,
                    topic=topic,
                    summary=f"Strong concrete depth on {topic} ({avg}/5).",
                    score=avg,
                    turns_observed=len(evs),
                    strong_turns=strong_turns,
                    evidence=evs[-1].whisper_to_interviewer,
                )
            )
        else:
            weak_text = next((e.detected_weak_area for e in reversed(evs) if e.detected_weak_area), None)
            detail = weak_text.split(":", 1)[-1].strip() if weak_text else "answers lacked concrete specifics"
            observations.append(
                Observation(
                    category=MemoryCategory.WEAK_AREA,
                    topic=topic,
                    summary=f"{topic} ({avg}/5): {detail}.".replace("..", "."),
                    score=avg,
                    turns_observed=len(evs),
                    strong_turns=strong_turns,
                    evidence=evs[-1].whisper_to_interviewer,
                )
            )

    if graded:
        avg_clarity = sum(e.clarity for e in graded) / len(graded)
        if avg_clarity <= LOW_CLARITY_AVG:
            observations.append(
                Observation(
                    category=MemoryCategory.COMMUNICATION_HABIT,
                    topic="Answer clarity",
                    summary=(
                        "Answers tend to be too brief or unclear to assess; "
                        "state the approach and trade-off up front."
                    ),
                    score=round(avg_clarity, 1),
                    turns_observed=len(graded),
                )
            )

    for text in user_turns:
        if _NOISE_RE.search(text):
            observations.append(
                Observation(
                    category=MemoryCategory.COMMUNICATION_HABIT,
                    topic="Small talk",
                    summary=text.strip()[:120],
                    is_noise=True,
                    evidence=text.strip()[:120],
                )
            )

    return observations


def user_turns_from_history(history: Sequence[Dict[str, str]]) -> List[str]:
    return [m.get("content", "") for m in history if m.get("role") == "user"]
