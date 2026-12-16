from __future__ import annotations

from abc import ABC, abstractmethod
from typing import AsyncIterator, Dict, List, Optional


class ProviderError(Exception):
    """Normalized upstream LLM error carrying HTTP status & optional Retry-After."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        retry_after_s: Optional[float] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after_s = retry_after_s


class LLMProvider(ABC):
    """Standard plug-in interface every LLM provider (OpenAI, Groq, Gemini, Mock) implements."""

    name: str
    model: str

    @abstractmethod
    async def stream_chat(
        self,
        messages: List[Dict[str, str]],
        max_tokens: int = 160,
        temperature: float = 0.5,
    ) -> AsyncIterator[str]:
        """Yield streamed text deltas."""
        yield ""  # pragma: no cover
