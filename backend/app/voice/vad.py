from __future__ import annotations

from enum import Enum
from typing import List

import numpy as np


class VADEventType(str, Enum):
    SPEECH_START = "speech_start"
    SPEECH_END = "speech_end"
    BARGE_IN = "barge_in"


class VoiceActivityDetector:
    """Plain-English 'Is Someone Talking?' sensor for 16-bit mono PCM audio chunks.

    - Ignores brief clicks/coughs shorter than `barge_in_ms` (default 200ms).
    - Emits `BARGE_IN` + `SPEECH_START` if the candidate sustains speech while AI is talking.
    - Waits `end_of_turn_silence_ms` (default 600ms) of quiet before declaring `SPEECH_END`
      so quick mid-sentence breaths don't cut the candidate off.
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        chunk_ms: int = 20,
        energy_threshold: float = 0.02,
        barge_in_ms: int = 200,
        end_of_turn_silence_ms: int = 600,
        ai_speaking_threshold_multiplier: float = 1.4,
    ) -> None:
        self.sample_rate = sample_rate
        self.chunk_ms = chunk_ms
        self.energy_threshold = energy_threshold
        self.ai_speaking_threshold_multiplier = ai_speaking_threshold_multiplier

        self.end_of_turn_silence_ms = end_of_turn_silence_ms
        self.min_speech_chunks = max(1, round(barge_in_ms / chunk_ms))
        self._min_silence_chunks = max(1, round(end_of_turn_silence_ms / chunk_ms))

        self.is_speaking: bool = False
        self._consecutive_speech_chunks: int = 0
        self._consecutive_silence_chunks: int = 0

    @property
    def hears_voice(self) -> bool:
        """The last chunk was loud, even if it is too early to call it speech."""
        return self._consecutive_speech_chunks > 0

    @staticmethod
    def compute_rms(pcm_bytes: bytes) -> float:
        """Compute normalized RMS loudness in [0.0, 1.0] for 16-bit signed PCM audio."""
        if not pcm_bytes:
            return 0.0
        # Trim any trailing odd byte safely
        usable = len(pcm_bytes) - (len(pcm_bytes) % 2)
        if usable <= 0:
            return 0.0
        samples = np.frombuffer(pcm_bytes[:usable], dtype=np.int16).astype(np.float32) / 32768.0
        return float(np.sqrt(np.mean(samples * samples)))

    def process_chunk(self, pcm_bytes: bytes, ai_is_speaking: bool = False) -> List[VADEventType]:
        """Inspect one 20ms audio slice and return any state-change events."""
        rms = self.compute_rms(pcm_bytes)
        # Slightly raise threshold while AI is playing to help resist laptop speaker bleed
        active_threshold = (
            self.energy_threshold * self.ai_speaking_threshold_multiplier
            if ai_is_speaking
            else self.energy_threshold
        )
        has_voice = rms >= active_threshold
        events: List[VADEventType] = []

        if has_voice:
            self._consecutive_silence_chunks = 0
            self._consecutive_speech_chunks += 1

            if not self.is_speaking and self._consecutive_speech_chunks >= self.min_speech_chunks:
                self.is_speaking = True
                if ai_is_speaking:
                    events.append(VADEventType.BARGE_IN)
                events.append(VADEventType.SPEECH_START)
        else:
            self._consecutive_speech_chunks = 0
            if self.is_speaking:
                self._consecutive_silence_chunks += 1
                if self._consecutive_silence_chunks >= self._min_silence_chunks:
                    self.is_speaking = False
                    self._consecutive_silence_chunks = 0
                    events.append(VADEventType.SPEECH_END)

        return events

    def reset(self) -> None:
        self.is_speaking = False
        self._consecutive_speech_chunks = 0
        self._consecutive_silence_chunks = 0
