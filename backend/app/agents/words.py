"""Whole-word matching. "ms" must not match inside "systems", nor "AWS" inside "laws"."""

from __future__ import annotations

import re


def word_pattern(expression: str, flags: int = re.IGNORECASE) -> re.Pattern[str]:
    """Match the expression only where no letter touches it. Digits may: "200ms"."""
    return re.compile(rf"(?<![A-Za-z])(?:{expression})(?![A-Za-z])", flags)
