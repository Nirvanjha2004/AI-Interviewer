from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional


@dataclass(frozen=True)
class RoleRetryPolicy:
    """Voice-aware timeout & retry budgets tuned per agent role."""

    role: str
    first_token_timeout_s: float
    max_retries: int
    base_backoff_s: float
    max_retry_after_s: float

    def backoff_delay_s(self, attempt: int) -> float:
        """Jittered exponential backoff so retries never pile up simultaneously."""
        raw = self.base_backoff_s * (2**attempt)
        jitter = random.uniform(0.0, raw * 0.25)
        return raw + jitter

    def should_retry_on_429(self, retry_after_s: Optional[float]) -> bool:
        """Never sleep 15s on a live voice call — jump straight to Fallback instead!"""
        if retry_after_s is None:
            return True
        return retry_after_s <= self.max_retry_after_s


VOICE_POLICY = RoleRetryPolicy(
    role="interviewer",
    first_token_timeout_s=1.2,
    max_retries=1,
    base_backoff_s=0.12,
    max_retry_after_s=0.5,
)

BACKGROUND_POLICY = RoleRetryPolicy(
    role="background",
    first_token_timeout_s=4.5,
    max_retries=2,
    base_backoff_s=0.25,
    max_retry_after_s=2.0,
)


def policy_for_role(role: str) -> RoleRetryPolicy:
    if role == "interviewer":
        return VOICE_POLICY
    return BACKGROUND_POLICY


class CircuitBreaker:
    """Trips OPEN after consecutive failures so calls jump straight to Fallback (0ms wasted)."""

    def __init__(
        self,
        failure_threshold: int = 3,
        cooldown_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_s = cooldown_s
        self._clock = clock
        self._failures: Dict[str, int] = {}
        self._open_until: Dict[str, float] = {}

    def is_open(self, provider_name: str) -> bool:
        until = self._open_until.get(provider_name, 0.0)
        if until <= 0.0:
            return False
        if self._clock() >= until:
            # Cooldown expired -> allow a probe attempt
            self._open_until.pop(provider_name, None)
            self._failures[provider_name] = 0
            return False
        return True

    def record_failure(self, provider_name: str) -> None:
        count = self._failures.get(provider_name, 0) + 1
        self._failures[provider_name] = count
        if count >= self.failure_threshold:
            self._open_until[provider_name] = self._clock() + self.cooldown_s

    def record_success(self, provider_name: str) -> None:
        self._failures[provider_name] = 0
        self._open_until.pop(provider_name, None)

    def failure_count(self, provider_name: str) -> int:
        return self._failures.get(provider_name, 0)

    def status(self, provider_name: str) -> Dict[str, object]:
        open_now = self.is_open(provider_name)
        remaining = (
            max(0.0, round(self._open_until.get(provider_name, 0.0) - self._clock(), 1))
            if open_now
            else 0.0
        )
        return {
            "provider": provider_name,
            "state": "open" if open_now else "closed",
            "consecutive_failures": self.failure_count(provider_name),
            "cooldown_remaining_s": remaining,
        }
