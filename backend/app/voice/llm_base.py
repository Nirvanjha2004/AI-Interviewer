from __future__ import annotations

import asyncio
import json
from abc import ABC, abstractmethod
from typing import AsyncIterator, Dict, List

import httpx


class SentenceChunker:
    """Splits streamed LLM tokens into speakable clauses/sentences for low-latency TTS.

    Instead of waiting for a whole paragraph, emits immediately on '.', '?', '!',
    or on ',' once at least `min_comma_words` words have accumulated.
    """

    def __init__(self, min_comma_words: int = 8) -> None:
        self.min_comma_words = min_comma_words
        self._buffer: str = ""

    def feed(self, token: str) -> List[str]:
        self._buffer += token
        ready: List[str] = []

        while True:
            split_idx = self._find_split_index(self._buffer)
            if split_idx is None:
                break
            chunk = self._buffer[: split_idx + 1].strip()
            self._buffer = self._buffer[split_idx + 1 :]
            if chunk:
                ready.append(chunk)
        return ready

    def flush(self) -> List[str]:
        tail = self._buffer.strip()
        self._buffer = ""
        return [tail] if tail else []

    def _find_split_index(self, text: str) -> int | None:
        for i, ch in enumerate(text):
            if ch in ".?!":
                # Emit as soon as punctuation is followed by whitespace or end-of-token after a word
                if i + 1 < len(text) and text[i + 1].isspace():
                    return i
                if i == len(text) - 1 and len(text.strip()) > 1:
                    return i
            elif ch == ",":
                words_before = len(text[: i + 1].split())
                if words_before >= self.min_comma_words and (
                    i == len(text) - 1 or text[i + 1].isspace()
                ):
                    return i
        return None


class StreamingLLM(ABC):
    """Plug-in interface for Phase 1's placeholder Interviewer voice responder."""

    @abstractmethod
    async def stream_reply(self, history: List[Dict[str, str]]) -> AsyncIterator[str]:
        """Yield reply text chunks as they are generated."""
        yield ""  # pragma: no cover


class MockStreamingLLM(StreamingLLM):
    """Zero-key local dev & TDD responder that streams crisp spoken-English replies."""

    FOLLOW_UPS = [
        "Got it, that sounds like a solid project. What was the hardest technical bottleneck you ran into?",
        "That makes sense. How did you measure whether your change actually improved reliability?",
        "Interesting trade-off. If traffic grew ten times overnight, which component would break first?",
        "Thanks for walking through that. What is one design decision you would do differently next time?",
    ]

    def __init__(self, token_delay_s: float = 0.015) -> None:
        self.token_delay_s = token_delay_s
        self._reply_index = 0

    async def stream_reply(self, history: List[Dict[str, str]]) -> AsyncIterator[str]:
        reply = self.FOLLOW_UPS[self._reply_index % len(self.FOLLOW_UPS)]
        self._reply_index += 1
        words = reply.split(" ")
        for idx, word in enumerate(words):
            suffix = " " if idx < len(words) - 1 else ""
            yield word + suffix
            if self.token_delay_s > 0:
                await asyncio.sleep(self.token_delay_s)


class OpenAICompatStreamingLLM(StreamingLLM):
    """Streams replies from any OpenAI-compatible chat endpoint (OpenAI, Groq, Gemini, Ollama)."""

    SYSTEM_PROMPT = (
        "You are a friendly, sharp software engineering mock interviewer on a live voice call. "
        "Keep every reply to 1-2 short spoken sentences with NO markdown, NO bullet lists, and end "
        "with one clear follow-up question."
    )

    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model

    async def stream_reply(self, history: List[Dict[str, str]]) -> AsyncIterator[str]:
        messages = [{"role": "system", "content": self.SYSTEM_PROMPT}, *history[-10:]]
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "messages": messages,
            "stream": True,
            "temperature": 0.6,
            "max_tokens": 120,
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            async with client.stream(
                "POST", f"{self._base_url}/chat/completions", headers=headers, json=payload
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data = line[6:].strip()
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    delta = chunk["choices"][0].get("delta", {}).get("content")
                    if delta:
                        yield delta
