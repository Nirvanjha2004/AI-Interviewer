"""Shared test setup.

Runs before any test module imports `app`, so the module-level `settings`
(and `app.main.app`) use in-memory databases and never write into the repo.
"""

import os

os.environ.setdefault("LEDGER_DB_PATH", ":memory:")
os.environ.setdefault("MEMORY_DB_PATH", ":memory:")
os.environ.setdefault("AUTH_DB_PATH", ":memory:")
os.environ.setdefault("HISTORY_DB_PATH", ":memory:")
# A local .env with live providers must not make the tests call (and pay for) them.
os.environ.setdefault("STT_PROVIDER", "mock")
os.environ.setdefault("TTS_PROVIDER", "mock")
os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("FALLBACK_LLM_PROVIDER", "mock")
