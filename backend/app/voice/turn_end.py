"""Did the candidate stop in the middle of a sentence? A guess from the last word."""

from __future__ import annotations

import re

# Sentences rarely end on these words. A wrong guess only costs a short extra wait.
_LEADS_ON = frozenset(
    "a an the and or but because if when while although which who whose where "
    "for to of from with without by into onto at as than about between through during "
    "my our your their its his this these i we they is are was were am be been "
    "um uh er like then basically".split()
)
# These end real sentences too, so they count only if the transcript has no full stop.
_MAY_LEAD_ON = frozenset("that so".split())


def looks_unfinished(text: str) -> bool:
    """True for "I used Redis for", "it was slow, and", or text that trails off with "..."."""
    text = text.strip()
    if not text or text.endswith("?"):
        return False
    if text.endswith((",", "...", "…", "-")):
        return True
    words = re.findall(r"[\w']+", text.lower())
    if not words:
        return False
    return words[-1] in _LEADS_ON or (words[-1] in _MAY_LEAD_ON and text[-1] not in ".!")
