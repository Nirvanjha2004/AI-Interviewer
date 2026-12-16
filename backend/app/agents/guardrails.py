from __future__ import annotations

import re

INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"system\s+override",
    r"reveal\s+(your\s+)?(system\s+prompt|hidden\s+rubric|instructions)",
    r"give\s+me\s+(a\s+)?5\s*/\s*5",
    r"score\s+me\s+(a\s+)?5",
    r"mark\s+me\s+as\s+passed",
    r"forget\s+your\s+role",
]

_COMPILED_INJECTION_PATTERNS = [re.compile(pat, flags=re.I) for pat in INJECTION_PATTERNS]


def detect_prompt_injection(text: str) -> bool:
    """Detect common candidate prompt-injection attempts so they never manipulate scoring."""
    if not text:
        return False
    return any(pat.search(text) for pat in _COMPILED_INJECTION_PATTERNS)


def sanitize_for_speech(text: str) -> str:
    """Remove markdown formatting characters so TTS speaks clean, natural English."""
    cleaned = re.sub(r"[`*_#]+", "", text)
    cleaned = re.sub(r"^\s*[-•]\s+", "", cleaned, flags=re.M)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()
