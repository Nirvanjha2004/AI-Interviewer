from __future__ import annotations

import asyncio
from typing import AsyncIterator, Callable, Dict, List, Optional

from app.gateway.providers.base import LLMProvider, ProviderError


class MockLLMProvider(LLMProvider):
    """Zero-key local & chaos-testing LLM provider with controllable failure injection."""

    def __init__(
        self,
        name: str = "primary",
        model: str = "mock-primary",
        reply_text: Optional[str] = None,
        reply_builder: Optional[Callable[[List[Dict[str, str]]], str]] = None,
        token_delay_s: float = 0.0,
        first_token_delay_s: float = 0.0,
        fail_status_code: Optional[int] = None,
        retry_after_s: Optional[float] = None,
        fail_after_tokens: Optional[int] = None,
    ) -> None:
        self.name = name
        self.model = model
        self.reply_text = reply_text
        self.reply_builder = reply_builder
        self.token_delay_s = token_delay_s
        self.first_token_delay_s = first_token_delay_s
        self.fail_status_code = fail_status_code
        self.retry_after_s = retry_after_s
        self.fail_after_tokens = fail_after_tokens
        self.call_count = 0

    def set_outage(self, enabled: bool, status_code: int = 503) -> None:
        """Toggle simulated outage live for Chaos Testing."""
        self.fail_status_code = status_code if enabled else None

    async def stream_chat(
        self,
        messages: List[Dict[str, str]],
        max_tokens: int = 160,
        temperature: float = 0.5,
    ) -> AsyncIterator[str]:
        self.call_count += 1

        if self.first_token_delay_s > 0:
            await asyncio.sleep(self.first_token_delay_s)

        if self.fail_status_code is not None:
            raise ProviderError(
                f"Simulated HTTP {self.fail_status_code} from {self.name}",
                status_code=self.fail_status_code,
                retry_after_s=self.retry_after_s,
            )

        if self.reply_text is not None:
            text = self.reply_text
        elif self.reply_builder is not None:
            text = self.reply_builder(messages)
        else:
            text = "Good point. Can you walk me through the trade-offs you measured in production?"

        words = text.split(" ")
        for idx, word in enumerate(words):
            if self.fail_after_tokens is not None and idx >= self.fail_after_tokens:
                raise ProviderError(f"Simulated mid-stream drop on {self.name}", status_code=502)
            suffix = " " if idx < len(words) - 1 else ""
            yield word + suffix
            if self.token_delay_s > 0:
                await asyncio.sleep(self.token_delay_s)
