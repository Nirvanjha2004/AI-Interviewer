from __future__ import annotations

import asyncio
import time
from dataclasses import replace
from typing import AsyncIterator, Awaitable, Callable, Dict, List, Optional

from app.gateway.cost_ledger import CostLedger, LLMCallRecord
from app.gateway.pricing import compute_cost_usd, estimate_tokens
from app.gateway.providers.base import LLMProvider, ProviderError
from app.gateway.retry_policy import CircuitBreaker, RoleRetryPolicy, policy_for_role

TelemetryHook = Callable[[LLMCallRecord], Awaitable[None]]


class LLMGateway:
    """Central Portkey-style Traffic Controller for all LLM calls.

    Provides:
    - Role-aware voice-fast first-token timeouts & jittered retries
    - Circuit Breaker that skips unhealthy primary providers immediately
    - Automatic Fallback Provider (both before word #1 and seamless mid-sentence continuation)
    - Accurate Token & USD Cost Ledger (even when cancelled mid-sentence by user Barge-In)
    """

    def __init__(
        self,
        primary: LLMProvider,
        fallback: Optional[LLMProvider] = None,
        ledger: Optional[CostLedger] = None,
        circuit_breaker: Optional[CircuitBreaker] = None,
        policy_override: Optional[RoleRetryPolicy] = None,
        voice_first_token_timeout_s: Optional[float] = None,
    ) -> None:
        self._voice_timeout_s = voice_first_token_timeout_s
        self.primary = primary
        self.fallback = fallback
        self.ledger = ledger or CostLedger(":memory:")
        self.circuit_breaker = circuit_breaker or CircuitBreaker()
        self._policy_override = policy_override

    def policy(self, role: str) -> RoleRetryPolicy:
        policy = self._policy_override or policy_for_role(role)
        if role == "interviewer" and self._voice_timeout_s and not self._policy_override:
            policy = replace(policy, first_token_timeout_s=self._voice_timeout_s)
        return policy

    def health_snapshot(self) -> Dict[str, object]:
        return {
            "primary": {
                "model": self.primary.model,
                **self.circuit_breaker.status(self.primary.name),
            },
            "fallback": (
                {
                    "model": self.fallback.model,
                    **self.circuit_breaker.status(self.fallback.name),
                }
                if self.fallback
                else None
            ),
        }

    async def _stream_with_first_token_timeout(
        self,
        provider: LLMProvider,
        messages: List[Dict[str, str]],
        first_token_timeout_s: float,
        max_tokens: int,
        temperature: float,
    ) -> AsyncIterator[str]:
        gen = provider.stream_chat(messages, max_tokens=max_tokens, temperature=temperature)
        aiter = gen.__aiter__()
        try:
            first_token = await asyncio.wait_for(aiter.__anext__(), timeout=first_token_timeout_s)
        except StopAsyncIteration as exc:  # silence on a voice call is a failure
            raise ProviderError(f"{provider.name} returned an empty reply", status_code=502) from exc
        except asyncio.TimeoutError as exc:
            raise ProviderError(
                f"{provider.name} first-token timeout ({first_token_timeout_s}s)",
                status_code=504,
            ) from exc

        yield first_token
        async for token in aiter:
            yield token

    async def stream_text(
        self,
        messages: List[Dict[str, str]],
        role: str = "interviewer",
        session_id: str = "default",
        turn_id: int = 0,
        max_tokens: int = 160,
        temperature: float = 0.5,
        on_call_logged: Optional[TelemetryHook] = None,
    ) -> AsyncIterator[str]:
        policy = self.policy(role)
        tokens_in = estimate_tokens(" ".join(m.get("content", "") for m in messages))

        start_ts = time.perf_counter()
        first_token_ts: Optional[float] = None
        emitted_chunks: List[str] = []
        retries = 0
        fallback_used = False
        cancelled = False
        active_provider: LLMProvider = self.primary

        try:
            # Step 1: Try Primary if circuit breaker is closed
            primary_succeeded = False
            if not self.circuit_breaker.is_open(self.primary.name):
                for attempt in range(policy.max_retries + 1):
                    active_provider = self.primary
                    try:
                        async for token in self._stream_with_first_token_timeout(
                            self.primary,
                            messages,
                            first_token_timeout_s=policy.first_token_timeout_s,
                            max_tokens=max_tokens,
                            temperature=temperature,
                        ):
                            if first_token_ts is None:
                                first_token_ts = time.perf_counter()
                            emitted_chunks.append(token)
                            yield token
                        self.circuit_breaker.record_success(self.primary.name)
                        primary_succeeded = True
                        break
                    except asyncio.CancelledError:
                        # User Barge-In! Never retry and never trip circuit breaker!
                        cancelled = True
                        raise
                    except ProviderError as err:
                        self.circuit_breaker.record_failure(self.primary.name)
                        # If we already spoke words out loud, break straight to mid-sentence fallback!
                        if emitted_chunks:
                            break
                        # On 429 with long Retry-After, jump straight to fallback instead of sleeping
                        if err.status_code == 429 and not policy.should_retry_on_429(err.retry_after_s):
                            break
                        if attempt < policy.max_retries:
                            retries += 1
                            await asyncio.sleep(policy.backoff_delay_s(attempt))
                        else:
                            retries += 1

            # Step 2: Failover to Backup Provider if Primary skipped or failed
            if not primary_succeeded:
                if self.fallback is None:
                    raise ProviderError("Primary LLM failed and no fallback provider is configured.")

                fallback_used = True
                active_provider = self.fallback
                fallback_messages = list(messages)
                if emitted_chunks:
                    already_spoken = "".join(emitted_chunks).strip()
                    fallback_messages.append(
                        {
                            "role": "system",
                            "content": (
                                "Continue seamlessly from these already-spoken words without "
                                f"repeating them: {already_spoken}"
                            ),
                        }
                    )

                try:
                    async for token in self._stream_with_first_token_timeout(
                        self.fallback,
                        fallback_messages,
                        first_token_timeout_s=max(policy.first_token_timeout_s, 3.0),
                        max_tokens=max_tokens,
                        temperature=temperature,
                    ):
                        if first_token_ts is None:
                            first_token_ts = time.perf_counter()
                        emitted_chunks.append(token)
                        yield token
                    self.circuit_breaker.record_success(self.fallback.name)
                except asyncio.CancelledError:
                    cancelled = True
                    raise

        finally:
            end_ts = time.perf_counter()
            ttft_ms = (
                (first_token_ts - start_ts) * 1000.0
                if first_token_ts is not None
                else (end_ts - start_ts) * 1000.0
            )
            total_ms = (end_ts - start_ts) * 1000.0
            tokens_out = estimate_tokens("".join(emitted_chunks))
            cost_usd = compute_cost_usd(active_provider.model, tokens_in, tokens_out)

            record = LLMCallRecord(
                session_id=session_id,
                turn_id=turn_id,
                agent_role=role,
                provider=active_provider.name,
                model=active_provider.model,
                ttft_ms=round(ttft_ms, 2),
                total_ms=round(total_ms, 2),
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                retries=retries,
                fallback_used=fallback_used,
                cancelled=cancelled,
                cost_usd=cost_usd,
            )
            self.ledger.record_call(record)
            if on_call_logged is not None and not cancelled:
                await on_call_logged(record)
