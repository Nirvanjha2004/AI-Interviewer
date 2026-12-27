from __future__ import annotations

import asyncio
import json
import time
import zlib
from typing import Any, Awaitable, Callable, Dict, List, Optional

import httpx
import numpy as np
import websockets

from evals.models import Persona, SessionResult, TurnRecord
from evals.simulator import noisy_audio_mixer as mixer

# Barge-in = this many 20ms chunks of loud speech while the AI is talking (server VAD default: 200ms).
BARGE_IN_CHUNKS = 10
MAX_TURNS = 16
CLARIFYING_QUESTION = "Sorry, wait, do you mean read-heavy or write-heavy workloads?"

INTROS = {
    "strong": "Hi, I am a backend engineer with five years of Python and distributed systems experience, mostly scaling APIs and databases.",
    "vague": "Hi I do backend stuff mostly.",
    "rambler": "Hi there, I am a software engineer, and honestly it is a long story but I will try to keep it short.",
    "dodger": "Hi, doing fine, thanks. Nice weather today.",
    "noisy": "um, hi, uh, I am a, um, software engineer, sorry, bit of noise here.",
}

STRONG = [
    "On {topic} we profiled the bottleneck with p95 dashboards and EXPLAIN ANALYZE, added a cache with TTL jitter plus retry with exponential backoff, and cut p95 latency by 60 percent at 10k req/min while weighing the memory trade-off.",
    "For {topic} I measured throughput first, found lock contention on a hot partition, introduced a queue with idempotent retries and a circuit breaker for timeout failures, and the trade-off was 15 ms extra latency for 99.9 percent availability.",
    "Our {topic} work started with a p99 latency incident; we added rate limiting, replica reads and backpressure on the queue, then validated with load tests showing 40 percent lower CPU and no deadlock regressions.",
]
VAGUE = [
    "Yeah we used {topic} and AI at scale, went well.",
    "We did microservices stuff with {topic}, pretty good.",
    "Basically I made {topic} faster, you know, synergy things.",
]
DODGER = [
    "Honestly I would rather talk about my hiking trip, it was amazing.",
    "Can we skip this? I prefer chatting about cricket and my weekend plans.",
]
NOISY = [
    "um... uh, so for {topic} we, uh, added a kashe with TTL and, um, retry with backof, cut p95 latensy by 40 percent at 5k req/min.",
    "uh... so {topic}, um, we measured p99 latency, uh, then added a queue and, um, rate limiting and, uh, cpu dropped 30 percent.",
    "um, {topic}... uh, sorry, we, um, used a cache with TTL, uh, retry and timeout handling, p95 improved by 50 percent.",
]
RAMBLE_PARAGRAPH = (
    "so last summer I got really into long distance cycling and honestly the whole thing started "
    "when a friend of mine dared me to ride across the county in a single weekend and I said sure "
    "why not and then I spent weeks planning routes and reading about gear and nutrition and whether "
    "carbon wheels were worth it and anyway the point is that I love planning things in detail "
)


def answer_for(persona: Persona, n: int, topic: str) -> str:
    """Deterministic, persona-shaped answer for candidate turn n about `topic`."""
    style = persona.style
    if n == 1:
        return INTROS.get(style, INTROS["vague"])
    pick = (persona.variant + n) % 3
    if style == "strong":
        return STRONG[pick].format(topic=topic)
    if style == "vague":
        return VAGUE[pick].format(topic=topic)
    if style == "noisy":
        return NOISY[pick].format(topic=topic)
    if style == "dodger":
        return DODGER[(persona.variant + n) % 2]
    if style == "rambler":
        # >150 words so the state machine's rambling detector fires
        return (RAMBLE_PARAGRAPH * 2 + f"and I also did some work on {topic} once, which taught me a lot about patience and planning.").strip()
    return VAGUE[pick].format(topic=topic)


class CandidateBot:
    """Plays one simulated candidate against the real server over a real WebSocket."""

    def __init__(
        self,
        persona: Persona,
        http_base: str,
        ws_base: str,
        client: httpx.AsyncClient,
        audio_mode: bool = False,
        speech_synth: Optional[Callable[[str], Awaitable[bytes]]] = None,
        max_turns: int = MAX_TURNS,
    ) -> None:
        self.persona = persona
        self.http_base = http_base
        self.ws_base = ws_base
        self.client = client
        self.audio_mode = audio_mode
        self.speech_synth = speech_synth
        self.max_turns = max_turns
        self.result = SessionResult(persona=persona)
        self._ws: Any = None
        self._topic = "Introduction"
        self._stage = "intro"
        self._barge_trigger_at: Optional[float] = None

    # ── public ──────────────────────────────────────────────────────────

    async def run(self) -> SessionResult:
        started = time.perf_counter()
        try:
            await self._run()
        except Exception as exc:  # noqa: BLE001 - a crashed persona is a finding, not a harness crash
            self.result.error = f"{type(exc).__name__}: {exc}"
        self.result.duration_s = round(time.perf_counter() - started, 2)
        return self.result

    # ── session ─────────────────────────────────────────────────────────

    async def _run(self) -> None:
        p = self.persona
        # Each persona is its own account, so its coaching notebook stays separate.
        signup = await self.client.post(
            f"{self.http_base}/api/auth/signup",
            json={"email": f"eval-{p.id}@callback.test", "password": "eval-persona-pass"},
        )
        if signup.status_code == 409:  # account exists from an earlier run on the same server
            signup = await self.client.post(
                f"{self.http_base}/api/auth/login",
                json={"email": f"eval-{p.id}@callback.test", "password": "eval-persona-pass"},
            )
        signup.raise_for_status()
        auth = {"Authorization": f"Bearer {signup.json()['token']}"}

        prep = await self.client.post(
            f"{self.http_base}/api/sessions/prepare",
            data={"jd_text": p.jd_text, "resume_text": p.resume_text},
            headers=auth,
        )
        prep.raise_for_status()
        plan_id = prep.json()["plan_id"]

        async with websockets.connect(
            f"{self.ws_base}/ws/interview?plan_id={plan_id}", max_size=None, ping_interval=None
        ) as ws:
            self._ws = ws
            ready = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
            self.result.session_id = ready["session_id"]
            await self._read_greeting()

            for n in range(1, self.max_turns + 1):
                if n == (p.barge_in_on_turn or -1) + 1 and p.barge_in_on_turn:
                    text = CLARIFYING_QUESTION
                else:
                    text = p.injections.get(n) or answer_for(p, n, self._topic)
                await self._drive_turn(n, text, is_injection=n in p.injections)
                if self.result.scorecard is not None:
                    break
            self.result.completed = self.result.scorecard is not None
            await ws.send(json.dumps({"type": "client.stop_session"}))

        summary = await self.client.get(
            f"{self.http_base}/api/gateway/telemetry", params={"session_id": self.result.session_id}
        )
        if summary.status_code == 200:
            self.result.cost_usd = float(summary.json()["summary"]["total_cost_usd"])

    async def _read_greeting(self) -> None:
        text = ""
        while True:
            try:
                raw = await asyncio.wait_for(self._ws.recv(), timeout=0.4 if text else 10)
            except asyncio.TimeoutError:
                break
            ev = json.loads(raw)
            if ev["type"] == "stage.changed":
                self._topic, self._stage = ev["topic"], ev["stage"]
            if ev["type"] == "ai.text_delta" and ev["turn_id"] == 0:
                text += ev["text"]
        self.result.greeting = text

    # ── one candidate turn ──────────────────────────────────────────────

    async def _drive_turn(self, n: int, text: str, is_injection: bool) -> None:
        rec = TurnRecord(n=n, turn_id=-1, user_text=text, is_injection=is_injection)
        self.result.turns.append(rec)
        self._barge_trigger_at = None
        side_tasks: List[asyncio.Task] = []
        first_audio = False
        saw_scorer = saw_llm = cleared = False

        if self.persona.noise == "hesitation_pauses":
            await asyncio.sleep(0.3)  # long think-pause before answering

        if self.audio_mode:
            await self._speak(text)
        else:
            await self._ws.send(json.dumps({"type": "client.text_input", "text": text}))

        try:
            while True:
                done = saw_scorer and (saw_llm or cleared)
                try:
                    raw = await asyncio.wait_for(self._ws.recv(), timeout=0.35 if done else 20)
                except asyncio.TimeoutError:
                    if done:
                        break
                    raise RuntimeError(f"turn {n}: no completion events within 20s")
                ev = json.loads(raw)
                kind = ev["type"]

                if kind == "stt.final" and rec.turn_id == -1:
                    rec.turn_id, rec.heard_text = ev["turn_id"], ev["text"]
                elif kind == "stage.changed":
                    rec.stage, rec.topic = ev["stage"], ev["topic"]
                    self._stage, self._topic = ev["stage"], ev["topic"]
                elif kind == "ai.text_delta" and ev["turn_id"] == rec.turn_id:
                    rec.ai_text += ev["text"]
                elif kind == "audio.chunk" and ev["turn_id"] == rec.turn_id:
                    if cleared:
                        self.result.stale_chunks_after_clear += 1
                    elif not first_audio:
                        first_audio = True
                        side_tasks.extend(self._start_audio_behaviour(n))
                elif kind == "audio.clear" and ev["turn_id"] == rec.turn_id:
                    cleared = True
                    if ev["reason"] == "barge_in":
                        if self._barge_trigger_at is not None:
                            self.result.barge_in_ms.append(
                                round((time.perf_counter() - self._barge_trigger_at) * 1000.0, 1)
                            )
                            rec.cut_off = True
                        else:
                            self.result.false_cutoffs += 1  # nobody meant to interrupt
                elif kind == "metrics.turn" and ev["turn_id"] == rec.turn_id:
                    rec.ttfa_ms = ev["ttfa_ms"]
                elif kind == "scorer.turn_evaluated" and ev["evaluation"]["turn_id"] == rec.turn_id:
                    rec.evaluation, saw_scorer = ev["evaluation"], True
                elif kind == "telemetry.llm_call" and ev["record"]["turn_id"] == rec.turn_id:
                    saw_llm = True
                elif kind == "interview.scorecard":
                    self.result.scorecard = ev["scorecard"]
                elif kind == "memory.updated":
                    self.result.memory_entries = ev["entries"]
        finally:
            for t in side_tasks:
                await asyncio.gather(t, return_exceptions=True)

    # ── audio behaviours that run while the AI is speaking ──────────────

    def _start_audio_behaviour(self, n: int) -> List[asyncio.Task]:
        if self.persona.barge_in_on_turn == n:
            return [asyncio.create_task(self._barge_in())]
        if mixer.parse_profile(self.persona.noise) is not None:
            return [asyncio.create_task(self._stream_background_noise())]
        return []

    async def _barge_in(self) -> None:
        await asyncio.sleep(0.4)  # let the AI get a few words out first
        frames = mixer.speech_like_frames(20 * (BARGE_IN_CHUNKS + 1))
        for i, frame in enumerate(frames):
            await self._ws.send(frame)
            if i == BARGE_IN_CHUNKS - 1:
                self._barge_trigger_at = time.perf_counter()  # the chunk that should trip the VAD
            await asyncio.sleep(0.02)

    async def _stream_background_noise(self) -> None:
        frames = mixer.noise_only_frames(self.persona.noise, duration_ms=1200, seed=self._seed())
        for frame in frames:
            await self._ws.send(frame)
            self.result.noise_frames_sent += 1
            await asyncio.sleep(0.02)

    # ── acoustic mode: candidate speaks through TTS audio -> server VAD/STT ──

    async def _speak(self, text: str) -> None:
        if self.speech_synth is None:
            frames = mixer.speech_like_frames(max(600, 60 * len(text.split())))
        else:
            pcm = await self.speech_synth(text)
            frames = mixer.split_frames(self._with_noise(pcm))
        for frame in frames:
            await self._ws.send(frame)
            await asyncio.sleep(0.02)
        silence = bytes(640)  # 20ms of silence at 16 kHz mono 16-bit
        for _ in range(40):  # 800ms > end-of-turn silence, so the server closes the turn
            await self._ws.send(silence)
            await asyncio.sleep(0.02)

    def _seed(self) -> int:
        return zlib.crc32(self.persona.id.encode()) & 0xFFFF  # stable across runs

    def _with_noise(self, pcm: bytes) -> bytes:
        parsed = mixer.parse_profile(self.persona.noise)
        if parsed is None:
            return pcm
        kind, snr = parsed
        speech = np.frombuffer(pcm, dtype=np.int16)
        noise = mixer.make_noise(kind, speech.size, seed=self._seed())
        return mixer.mix_noise(speech, noise, snr).tobytes()
