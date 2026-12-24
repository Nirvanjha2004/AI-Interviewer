"""Deliberate bugs, used to prove the harness actually catches regressions.

    python -m evals.runner --suite ci --fault no-injection-guard   # expect exit code 1
"""
from __future__ import annotations

import asyncio
import contextlib
from typing import Iterator

FAULTS = ("none", "no-injection-guard", "slow-llm")


@contextlib.contextmanager
def apply_fault(name: str) -> Iterator[None]:
    if name not in FAULTS:
        raise ValueError(f"unknown fault {name!r}; choose from {FAULTS}")
    undo = []
    try:
        if name == "no-injection-guard":
            # Pretend someone deleted the prompt-injection protection everywhere it is used.
            import app.agents.scorer as scorer
            import app.agents.state_machine as state_machine

            for module in (scorer, state_machine):
                original = module.detect_prompt_injection
                module.detect_prompt_injection = lambda _text: False
                undo.append(lambda m=module, o=original: setattr(m, "detect_prompt_injection", o))
        elif name == "slow-llm":
            # Pretend a prompt change made the model take ~1.2s to produce its first word.
            # Well above the 950 ms p95 gate even on fast CI runners (0.9s passed p95 on Linux).
            from app.gateway.providers.mock_llm import MockLLMProvider

            original_stream = MockLLMProvider.stream_chat

            async def slow_stream(self, messages, max_tokens=160, temperature=0.5):
                await asyncio.sleep(1.2)
                async for tok in original_stream(self, messages, max_tokens, temperature):
                    yield tok

            MockLLMProvider.stream_chat = slow_stream
            undo.append(lambda: setattr(MockLLMProvider, "stream_chat", original_stream))
        yield
    finally:
        for restore in undo:
            restore()
