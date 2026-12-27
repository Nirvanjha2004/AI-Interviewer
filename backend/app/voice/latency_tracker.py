from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

import numpy as np


@dataclass
class TurnTimestamps:
    turn_id: int
    t0_speech_end: float
    silence_ms: float = 0.0
    t1_stt_final: Optional[float] = None
    t2_llm_first_token: Optional[float] = None
    t3_tts_first_audio: Optional[float] = None


@dataclass(frozen=True)
class TurnMetrics:
    turn_id: int
    stt_ms: float
    llm_ttft_ms: float
    tts_ttfa_ms: float
    ttfa_ms: float
    perceived_ms: float


class LatencyTracker:
    """Four-stage voice stopwatch measuring TTFA (Time To First Audio) per turn."""

    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self._clock = clock
        self._turns: Dict[int, TurnTimestamps] = {}
        self._completed: List[TurnMetrics] = []

    def mark_user_speech_ended(self, turn_id: int, silence_ms: float = 0.0) -> None:
        """t0: The exact moment VAD/turn-taking decides the candidate finished speaking.

        `silence_ms` is how long they had already been quiet by then. TTFA leaves it out;
        perceived latency includes it.
        """
        self._turns[turn_id] = TurnTimestamps(
            turn_id=turn_id, t0_speech_end=self._clock(), silence_ms=silence_ms
        )

    def mark_stt_final(self, turn_id: int) -> None:
        """t1: Final transcript is locked in."""
        turn = self._turns.get(turn_id)
        if turn and turn.t1_stt_final is None:
            turn.t1_stt_final = self._clock()

    def mark_llm_first_token(self, turn_id: int) -> None:
        """t2: First word arrived from the AI brain."""
        turn = self._turns.get(turn_id)
        if turn and turn.t2_llm_first_token is None:
            turn.t2_llm_first_token = self._clock()

    def mark_tts_first_audio(self, turn_id: int) -> Optional[TurnMetrics]:
        """t3: First audio byte sent to the browser speaker. Returns TurnMetrics once per turn."""
        turn = self._turns.get(turn_id)
        if turn is None or turn.t3_tts_first_audio is not None:
            return None

        now = self._clock()
        turn.t3_tts_first_audio = now

        t0 = turn.t0_speech_end
        t1 = turn.t1_stt_final if turn.t1_stt_final is not None else t0
        t2 = turn.t2_llm_first_token if turn.t2_llm_first_token is not None else t1

        metrics = TurnMetrics(
            turn_id=turn_id,
            stt_ms=round(max(0.0, (t1 - t0) * 1000.0), 2),
            llm_ttft_ms=round(max(0.0, (t2 - t1) * 1000.0), 2),
            tts_ttfa_ms=round(max(0.0, (now - t2) * 1000.0), 2),
            ttfa_ms=round(max(0.0, (now - t0) * 1000.0), 2),
            perceived_ms=round(max(0.0, (now - t0) * 1000.0) + turn.silence_ms, 2),
        )
        self._completed.append(metrics)
        return metrics

    def summary(self) -> Dict[str, float | int]:
        """Compute session-level TTFA p50 and p95 latency."""
        if not self._completed:
            return {"turns": 0, "ttfa_p50_ms": 0.0, "ttfa_p95_ms": 0.0}
        ttfas = [m.ttfa_ms for m in self._completed]
        return {
            "turns": len(ttfas),
            "ttfa_p50_ms": round(float(np.percentile(ttfas, 50)), 2),
            "ttfa_p95_ms": round(float(np.percentile(ttfas, 95)), 2),
        }
