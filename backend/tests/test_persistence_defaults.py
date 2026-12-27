"""Batch 1: data must survive a server restart unless a test asks for :memory:."""

from __future__ import annotations

from app.config import Settings
from app.memory.schemas import MemoryCategory
from app.memory.store import MemoryStore


def test_default_settings_use_file_databases(monkeypatch):
    monkeypatch.delenv("LEDGER_DB_PATH", raising=False)
    monkeypatch.delenv("MEMORY_DB_PATH", raising=False)
    cfg = Settings(_env_file=None)
    assert cfg.ledger_db_path != ":memory:" and cfg.ledger_db_path.endswith(".db")
    assert cfg.memory_db_path != ":memory:" and cfg.memory_db_path.endswith(".db")


def test_test_suite_runs_on_in_memory_databases():
    # conftest.py pins both paths so tests never write files into the repo.
    from app.config import settings

    assert settings.ledger_db_path == ":memory:"
    assert settings.memory_db_path == ":memory:"


def test_memory_survives_reopening_the_file(tmp_path):
    db = tmp_path / "nested" / "memory.db"
    store = MemoryStore(db_path=str(db))
    item = store.add(
        user_id="u1",
        category=MemoryCategory.WEAK_AREA,
        topic="Rate Limiting",
        summary="Struggled to explain token buckets.",
        latest_score=2.0,
        source_session_id="s1",
    )
    store.close()

    reopened = MemoryStore(db_path=str(db))
    try:
        got = reopened.get(item.id)
        assert got is not None and got.topic == "Rate Limiting"
    finally:
        reopened.close()
