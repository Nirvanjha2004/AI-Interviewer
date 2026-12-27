from __future__ import annotations

import json
from typing import AsyncIterator, Dict, List

import httpx

from app.gateway.client_pool import HttpClientPool
from app.gateway.providers.base import LLMProvider, ProviderError


class OpenAICompatProvider(LLMProvider):
    """Streaming adapter for OpenAI, Groq, Gemini OpenAI-compat, and Ollama using shared HTTP/2 pool."""

    def __init__(
        self,
        name: str,
        api_key: str,
        base_url: str,
        model: str,
        pool: HttpClientPool,
    ) -> None:
        self.name = name
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self.model = model
        self._pool = pool

    async def stream_chat(
        self,
        messages: List[Dict[str, str]],
        max_tokens: int = 160,
        temperature: float = 0.5,
    ) -> AsyncIterator[str]:
        client = self._pool.get_client()
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            # The script for the mock model must never reach a real one.
            "messages": [m for m in messages if not m.get("content", "").startswith("__MOCK_REPLY__:")],
            "stream": True,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        try:
            async with client.stream(
                "POST", f"{self._base_url}/chat/completions", headers=headers, json=payload
            ) as response:
                if response.status_code >= 400:
                    retry_after_raw = response.headers.get("Retry-After")
                    retry_after = float(retry_after_raw) if retry_after_raw and retry_after_raw.isdigit() else None
                    body = (await response.aread()).decode("utf-8", errors="replace")[:200]
                    raise ProviderError(
                        f"{self.name} HTTP {response.status_code}: {body}",
                        status_code=response.status_code,
                        retry_after_s=retry_after,
                    )
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data = line[6:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if chunk.get("error"):
                        raise ProviderError(f"{self.name} error: {str(chunk['error'])[:200]}", status_code=502)
                    choices = chunk.get("choices") or [{}]  # some send usage-only chunks
                    delta = (choices[0].get("delta") or {}).get("content")
                    if delta:
                        yield delta
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name} network error: {exc}", status_code=503) from exc
