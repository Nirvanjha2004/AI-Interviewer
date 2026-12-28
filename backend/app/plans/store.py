from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from app.agents.schemas import InterviewPlan


class PlanStore:
    """Prep sheets by id, so the interview page can reload one after a refresh or a restart.

    Plans hold resume text, so they are kept only for `ttl_s` (a week by default).
    """

    def __init__(
        self,
        db_path: str = ":memory:",
        ttl_s: float = 7 * 24 * 3600,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.ttl_s = ttl_s
        self._clock = clock
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS plans (
                plan_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                plan_json TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def save(self, plan: InterviewPlan) -> None:
        now = self._clock()
        with self._lock:
            self._conn.execute("DELETE FROM plans WHERE created_at <= ?", (now - self.ttl_s,))
            self._conn.execute(
                "INSERT OR REPLACE INTO plans VALUES (?, ?, ?, ?)",
                (plan.plan_id, plan.user_id, plan.model_dump_json(), now),
            )
            self._conn.commit()

    def get(self, plan_id: str) -> Optional[InterviewPlan]:
        with self._lock:
            row = self._conn.execute(
                "SELECT plan_json, created_at FROM plans WHERE plan_id = ?", (plan_id,)
            ).fetchone()
        if row is None or row[1] <= self._clock() - self.ttl_s:
            return None
        return InterviewPlan.model_validate_json(row[0])
