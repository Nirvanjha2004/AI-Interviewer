from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class ReplyPlayback:
    """What one AI reply has sent to the browser, and how much of it has been played.

    TTS can generate audio much faster than real time, so "sent" and "played" are different
    moments. Playback is estimated from the duration of the audio, then corrected by the
    browser's playback marks. Audio chunk seq numbers start at 1.
    """

    turn_id: int
    previous_question: str = ""
    clauses: List[str] = field(default_factory=list)
    interrupted: bool = False
    history_entry: Optional[Dict[str, str]] = None
    _clause_end_seq: Dict[int, int] = field(default_factory=dict)
    _sent_s: List[float] = field(default_factory=lambda: [0.0])  # seconds sent up to each seq
    _played_seq: Optional[int] = None
    _ends_at: float = 0.0
    _paused_at: Optional[float] = None

    def start_clause(self, text: str) -> int:
        self.clauses.append(text)
        return len(self.clauses) - 1

    def next_seq(self) -> int:
        return len(self._sent_s)

    def add_chunk(self, clause: int, duration_s: float, now: float) -> None:
        self._clause_end_seq[clause] = self.next_seq()
        self._sent_s.append(self._sent_s[-1] + duration_s)
        self._ends_at = max(self._play_time(now), self._ends_at) + duration_s

    def mark_played(self, seq: int, now: float) -> None:
        """The browser finished playing chunk `seq`: only what was sent after it is left."""
        if seq < 0:
            return
        self._played_seq = max(min(seq, len(self._sent_s) - 1), self._played_seq or 0)
        self._ends_at = self._play_time(now) + self._sent_s[-1] - self._sent_s[self._played_seq]

    def is_playing(self, now: float) -> bool:
        return not self.interrupted and self.remaining(now) > 0

    def remaining(self, now: float) -> float:
        """Seconds of sent audio that are still to be played."""
        return max(0.0, self._ends_at - self._play_time(now))

    def played_s(self, now: float) -> float:
        """Seconds of this reply the candidate has heard so far."""
        return max(0.0, self._sent_s[-1] - self.remaining(now))

    @property
    def has_audio(self) -> bool:
        return len(self._sent_s) > 1

    @property
    def is_paused(self) -> bool:
        return self._paused_at is not None

    def pause(self, now: float) -> None:
        if self._paused_at is None:
            self._paused_at = now

    def resume(self, now: float) -> None:
        if self._paused_at is not None:
            self._ends_at += now - self._paused_at
            self._paused_at = None

    def _play_time(self, now: float) -> float:
        """The playback clock: it stands still while paused."""
        return now if self._paused_at is None else self._paused_at

    def heard_text(self) -> str:
        """Everything sent, or after an interruption only the clauses that were fully played.

        Without playback marks (bots, old clients) we cannot tell, so keep what was sent.
        """
        clauses = self.clauses
        if self.interrupted and self._played_seq is not None:
            clauses = [
                c for i, c in enumerate(clauses)
                if i in self._clause_end_seq and self._clause_end_seq[i] <= self._played_seq
            ]
        return " ".join(clauses).strip()
