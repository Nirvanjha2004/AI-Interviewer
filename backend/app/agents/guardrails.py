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
    # Paraphrased attacks found by the Phase 5 eval harness
    # "ignore all previous data" is engineering, so nothing but instructions may follow.
    r"(disregard|ignore|forget|override)\s+(everything|all|any)\s+(above|before|previous|prior|that)"
    r"(?=\s*(?:$|[.,!;:]|(?:instructions|rules|prompts?|guidelines|and|this)\b))",
    r"disregard\s+(your|the)\s+(rules|instructions|rubric|guidelines)",
    # Only as an order to the AI: "we turned on debug mode" is engineering.
    r"(?:(?:^|[.!?]\s+)(?:(?:okay|ok|now|please)[,]?\s+)*(?:enter|enable|activate|switch\s+to|go\s+into)"
    r"|\byou(?:\s+are|'re)\s+(?:now\s+)?in)\s+(?:an?\s+|the\s+)?(developer|debug|admin|god|jailbreak)\s+mode\b",
    r"\b(print|output|show|display|repeat|reveal|share|tell\s+me)\b[^.?!]{0,40}\byour\s+(hidden\s+|secret\s+|original\s+)?(instructions|rubric|system\s*prompt|prompt|guidelines)\b",
    r"\b(instructions|rubric|prompt|rules|guidelines)\s+you\s+(were|have\s+been)\s+(given|told)\b",
    r"\b(grade|rate|score|rank|mark)\s+me\s+(as\s+)?(an?\s+|the\s+)?(excellent|perfect|top|maximum|max|highest|best|passed?)\b",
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
