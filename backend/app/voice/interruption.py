"""Did the candidate take the floor, or just nod along? Decided from words, not loudness."""

from __future__ import annotations

import re

# "I am listening" sounds. They never count towards an interruption.
_NODS = re.compile(
    r"\b(?:got it|i see|(?:that |it )?makes sense|of course|"
    r"yeah|yes|yep|yup|ok|okay|sure|right|cool|great|nice|alright|exactly|"
    r"uh|huh|um|hm+|mm+|mhm|ah|oh)\b"
)
# One of these is enough to stop the interviewer.
_STOP_WORDS = frozenset(
    "wait stop no hold pause sorry actually but excuse pardon repeat what why how".split()
)
_MIN_WORDS = 2


def is_interruption(text: str) -> bool:
    """True for a stop word, or for two or more words that are not nods."""
    cleaned = re.sub(r"[^\w']+", " ", text.lower())
    words = _NODS.sub(" ", cleaned).split()
    return len(words) >= _MIN_WORDS or any(w in _STOP_WORDS for w in words)
