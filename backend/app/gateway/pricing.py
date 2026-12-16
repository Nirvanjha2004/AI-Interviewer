from __future__ import annotations

import math
from typing import Dict, Tuple

# (input_usd_per_1m_tokens, output_usd_per_1m_tokens)
MODEL_PRICING_PER_1M: Dict[str, Tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-2.5-flash": (0.15, 0.60),
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "mock-primary": (0.15, 0.60),
    "mock-fallback": (0.10, 0.40),
}

DEFAULT_PRICING_PER_1M: Tuple[float, float] = (0.15, 0.60)


def estimate_tokens(text: str) -> int:
    """Fast local token estimator (~4 chars per token) used when streams cancel mid-sentence."""
    cleaned = text.strip()
    if not cleaned:
        return 0
    return max(1, math.ceil(len(cleaned) / 4))


def compute_cost_usd(model: str, tokens_in: int, tokens_out: int) -> float:
    """Calculate exact USD cost for a single LLM call down to fractions of a cent."""
    in_rate, out_rate = MODEL_PRICING_PER_1M.get(model, DEFAULT_PRICING_PER_1M)
    cost = (max(0, tokens_in) * in_rate + max(0, tokens_out) * out_rate) / 1_000_000.0
    return round(cost, 8)
