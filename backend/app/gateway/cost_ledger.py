from __future__ import annotations

import sqlite3
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional


@dataclass(frozen=True)
class LLMCallRecord:
    session_id: str
    turn_id: int
    agent_role: str
    provider: str
    model: str
    ttft_ms: float
    total_ms: float
    tokens_in: int
    tokens_out: int
    retries: int
    fallback_used: bool
    cancelled: bool
    cost_usd: float
    created_at: float = 0.0

    def to_dict(self) -> Dict:
        data = asdict(self)
        if data["created_at"] == 0.0:
            data["created_at"] = time.time()
        return data


class CostLedger:
    """Lightweight SQLite ledger recording every LLM call's tokens, latency, retries & USD cost."""

    def __init__(self, db_path: str = ":memory:") -> None:
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS llm_calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                turn_id INTEGER NOT NULL,
                agent_role TEXT NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                ttft_ms REAL NOT NULL,
                total_ms REAL NOT NULL,
                tokens_in INTEGER NOT NULL,
                tokens_out INTEGER NOT NULL,
                retries INTEGER NOT NULL,
                fallback_used INTEGER NOT NULL,
                cancelled INTEGER NOT NULL,
                cost_usd REAL NOT NULL,
                created_at REAL NOT NULL
            )
            """
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_llm_calls_session ON llm_calls(session_id)"
        )
        self._conn.commit()

    def record_call(self, record: LLMCallRecord) -> None:
        ts = record.created_at or time.time()
        self._conn.execute(
            """
            INSERT INTO llm_calls (
                session_id, turn_id, agent_role, provider, model,
                ttft_ms, total_ms, tokens_in, tokens_out,
                retries, fallback_used, cancelled, cost_usd, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.session_id,
                record.turn_id,
                record.agent_role,
                record.provider,
                record.model,
                round(record.ttft_ms, 2),
                round(record.total_ms, 2),
                record.tokens_in,
                record.tokens_out,
                record.retries,
                int(record.fallback_used),
                int(record.cancelled),
                record.cost_usd,
                ts,
            ),
        )
        self._conn.commit()

    def get_session_summary(self, session_id: Optional[str] = None) -> Dict:
        where = "WHERE session_id = ?" if session_id else ""
        params = (session_id,) if session_id else ()

        row = self._conn.execute(
            f"""
            SELECT
                COUNT(*) AS total_calls,
                COALESCE(SUM(tokens_in), 0) AS total_tokens_in,
                COALESCE(SUM(tokens_out), 0) AS total_tokens_out,
                COALESCE(SUM(retries), 0) AS total_retries,
                COALESCE(SUM(fallback_used), 0) AS fallback_calls,
                COALESCE(SUM(cancelled), 0) AS cancelled_calls,
                COALESCE(SUM(cost_usd), 0.0) AS total_cost_usd,
                COALESCE(AVG(ttft_ms), 0.0) AS avg_ttft_ms
            FROM llm_calls {where}
            """,
            params,
        ).fetchone()

        role_rows = self._conn.execute(
            f"""
            SELECT agent_role, COALESCE(SUM(cost_usd), 0.0) AS role_cost
            FROM llm_calls {where}
            GROUP BY agent_role
            """,
            params,
        ).fetchall()

        return {
            "session_id": session_id or "all",
            "total_calls": int(row["total_calls"]),
            "total_tokens_in": int(row["total_tokens_in"]),
            "total_tokens_out": int(row["total_tokens_out"]),
            "total_retries": int(row["total_retries"]),
            "fallback_calls": int(row["fallback_calls"]),
            "cancelled_calls": int(row["cancelled_calls"]),
            "total_cost_usd": round(float(row["total_cost_usd"]), 8),
            "avg_ttft_ms": round(float(row["avg_ttft_ms"]), 2),
            "cost_by_role": {r["agent_role"]: round(float(r["role_cost"]), 8) for r in role_rows},
        }

    def get_recent_calls(self, session_id: Optional[str] = None, limit: int = 20) -> List[Dict]:
        if session_id:
            rows = self._conn.execute(
                "SELECT * FROM llm_calls WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM llm_calls ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        self._conn.close()
