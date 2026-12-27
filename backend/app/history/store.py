from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import List, Optional, Sequence

from pydantic import BaseModel, Field

from app.agents.schemas import FinalScorecard


class InterviewSummary(BaseModel):
    session_id: str
    role_title: str
    overall_score: float
    recommendation: str
    turns_evaluated: int
    created_at: float


class InterviewRecord(InterviewSummary):
    scorecard: FinalScorecard
    user_turns: List[str] = Field(default_factory=list)


class HistoryStore:
    """One row per finished interview, owned by a user id."""

    def __init__(self, db_path: str = ":memory:") -> None:
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS interviews (
                session_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                role_title TEXT NOT NULL,
                overall_score REAL NOT NULL,
                recommendation TEXT NOT NULL,
                turns_evaluated INTEGER NOT NULL,
                scorecard_json TEXT NOT NULL,
                user_turns_json TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_interviews_user ON interviews(user_id, created_at);
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def save(
        self, user_id: str, session_id: str, scorecard: FinalScorecard, user_turns: Sequence[str] = ()
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO interviews VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id, user_id, scorecard.role_title, scorecard.overall_score,
                    scorecard.recommendation, scorecard.turns_evaluated,
                    scorecard.model_dump_json(), json.dumps(list(user_turns)), time.time(),
                ),
            )
            self._conn.commit()

    @staticmethod
    def _summary(row: sqlite3.Row) -> InterviewSummary:
        return InterviewSummary(
            session_id=row["session_id"], role_title=row["role_title"],
            overall_score=row["overall_score"], recommendation=row["recommendation"],
            turns_evaluated=row["turns_evaluated"], created_at=row["created_at"],
        )

    def list_for_user(self, user_id: str, limit: int = 50) -> List[InterviewSummary]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM interviews WHERE user_id=? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        return [self._summary(r) for r in rows]

    def get(self, user_id: str, session_id: str) -> Optional[InterviewRecord]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM interviews WHERE session_id=? AND user_id=?", (session_id, user_id)
            ).fetchone()
        if row is None:
            return None
        return InterviewRecord(
            **self._summary(row).model_dump(),
            scorecard=FinalScorecard.model_validate_json(row["scorecard_json"]),
            user_turns=json.loads(row["user_turns_json"]),
        )

    def delete(self, user_id: str, session_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM interviews WHERE session_id=? AND user_id=?", (session_id, user_id)
            )
            self._conn.commit()
            return cur.rowcount > 0

    def delete_all_for_user(self, user_id: str) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM interviews WHERE user_id=?", (user_id,))
            self._conn.commit()
            return cur.rowcount
