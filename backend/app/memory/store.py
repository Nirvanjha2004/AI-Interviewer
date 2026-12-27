from __future__ import annotations

import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from app.memory.embeddings import Embedder, HashingEmbedder
from app.memory.schemas import (
    MemoryAuditEntry,
    MemoryCategory,
    MemoryItem,
    MemoryOp,
    MemoryStatus,
)


class MemoryStore:
    """Local SQLite notebook: curated memories + their meaning-vectors + an audit trail.

    Vectors are float32 blobs searched with NumPy cosine similarity (a candidate has
    tens of memories, not millions), so no Docker / vector DB is needed.
    """

    def __init__(self, db_path: str = ":memory:", embedder: Optional[Embedder] = None) -> None:
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.embedder: Embedder = embedder or HashingEmbedder()
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    latest_score REAL,
                    times_observed INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    source_session_id TEXT NOT NULL,
                    embedding BLOB NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_memories_user ON memories(user_id, status);
                CREATE TABLE IF NOT EXISTS memory_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    op TEXT NOT NULL,
                    memory_id TEXT,
                    topic TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    before_score REAL,
                    after_score REAL,
                    message TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_audit_user ON memory_audit_log(user_id, id);
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def _to_item(row: sqlite3.Row) -> MemoryItem:
        return MemoryItem(
            id=row["id"],
            user_id=row["user_id"],
            category=MemoryCategory(row["category"]),
            topic=row["topic"],
            summary=row["summary"],
            latest_score=row["latest_score"],
            times_observed=row["times_observed"],
            status=MemoryStatus(row["status"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            source_session_id=row["source_session_id"],
        )

    def _embed_blob(self, topic: str) -> bytes:
        return np.asarray(self.embedder.embed(topic), dtype=np.float32).tobytes()

    # ── Writes ──────────────────────────────────────────────────────────────

    def add(
        self,
        user_id: str,
        category: MemoryCategory,
        topic: str,
        summary: str,
        latest_score: Optional[float],
        source_session_id: str,
    ) -> MemoryItem:
        now = time.time()
        memory_id = f"mem_{uuid.uuid4().hex[:8]}"
        with self._lock:
            self._conn.execute(
                "INSERT INTO memories (id, user_id, category, topic, summary, latest_score,"
                " times_observed, status, created_at, updated_at, source_session_id, embedding)"
                " VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)",
                (
                    memory_id, user_id, category.value, topic, summary, latest_score,
                    MemoryStatus.ACTIVE.value, now, now, source_session_id,
                    self._embed_blob(topic),
                ),
            )
            self._conn.commit()
        return self.get(memory_id)  # type: ignore[return-value]

    def update(
        self,
        memory_id: str,
        *,
        category: Optional[MemoryCategory] = None,
        topic: Optional[str] = None,
        summary: Optional[str] = None,
        latest_score: Optional[float] = None,
        status: Optional[MemoryStatus] = None,
        source_session_id: Optional[str] = None,
        bump_observed: bool = False,
    ) -> Optional[MemoryItem]:
        current = self.get(memory_id)
        if current is None:
            return None
        new_topic = topic if topic is not None else current.topic
        with self._lock:
            self._conn.execute(
                "UPDATE memories SET category=?, topic=?, summary=?, latest_score=?, status=?,"
                " source_session_id=?, times_observed=?, updated_at=?, embedding=? WHERE id=?",
                (
                    (category or current.category).value,
                    new_topic,
                    summary if summary is not None else current.summary,
                    latest_score if latest_score is not None else current.latest_score,
                    (status or current.status).value,
                    source_session_id if source_session_id is not None else current.source_session_id,
                    current.times_observed + (1 if bump_observed else 0),
                    time.time(),
                    self._embed_blob(new_topic),
                    memory_id,
                ),
            )
            self._conn.commit()
        return self.get(memory_id)

    def hard_delete(self, memory_id: str, user_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM memories WHERE id=? AND user_id=?", (memory_id, user_id)
            )
            self._conn.commit()
            return cur.rowcount > 0

    def delete_all_for_user(self, user_id: str) -> int:
        """Privacy: remove every memory and every audit row (including deleted topics) for a user."""
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories WHERE user_id=?", (user_id,))
            self._conn.execute("DELETE FROM memory_audit_log WHERE user_id=?", (user_id,))
            self._conn.commit()
            return cur.rowcount

    # ── Reads ───────────────────────────────────────────────────────────────

    def get(self, memory_id: str) -> Optional[MemoryItem]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
        return self._to_item(row) if row else None

    def list_memories(
        self, user_id: str, status: Optional[MemoryStatus] = None
    ) -> List[MemoryItem]:
        sql = "SELECT * FROM memories WHERE user_id=?"
        args: list = [user_id]
        if status is not None:
            sql += " AND status=?"
            args.append(status.value)
        sql += " ORDER BY updated_at DESC, rowid DESC"
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        return [self._to_item(r) for r in rows]

    def search(
        self,
        user_id: str,
        query_vec: np.ndarray,
        top_k: int = 5,
        status: Optional[MemoryStatus] = None,
    ) -> List[Tuple[MemoryItem, float]]:
        """Top-k closest memories by meaning (cosine similarity), best first."""
        sql = "SELECT * FROM memories WHERE user_id=?"
        args: list = [user_id]
        if status is not None:
            sql += " AND status=?"
            args.append(status.value)
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        q = np.asarray(query_vec, dtype=np.float32)
        qn = float(np.linalg.norm(q))
        scored: List[Tuple[MemoryItem, float]] = []
        for row in rows:
            vec = np.frombuffer(row["embedding"], dtype=np.float32)
            vn = float(np.linalg.norm(vec))
            sim = float(np.dot(q, vec) / (qn * vn)) if qn > 0 and vn > 0 else 0.0
            scored.append((self._to_item(row), sim))
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:top_k]

    # ── Audit trail ─────────────────────────────────────────────────────────

    def log_audit(self, entry: MemoryAuditEntry) -> MemoryAuditEntry:
        created = entry.created_at or time.time()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO memory_audit_log (user_id, session_id, op, memory_id, topic, reason,"
                " before_score, after_score, message, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    entry.user_id, entry.session_id, entry.op.value, entry.memory_id, entry.topic,
                    entry.reason, entry.before_score, entry.after_score, entry.message, created,
                ),
            )
            self._conn.commit()
            row_id = int(cur.lastrowid or 0)
        return entry.model_copy(update={"id": row_id, "created_at": created})

    def get_audit_log(self, user_id: str, limit: int = 100) -> List[MemoryAuditEntry]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM memory_audit_log WHERE user_id=? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        return [
            MemoryAuditEntry(
                id=r["id"], user_id=r["user_id"], session_id=r["session_id"],
                op=MemoryOp(r["op"]), memory_id=r["memory_id"], topic=r["topic"],
                reason=r["reason"], before_score=r["before_score"], after_score=r["after_score"],
                message=r["message"], created_at=r["created_at"],
            )
            for r in rows
        ]
