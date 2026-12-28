"""Shared test setup.

Runs before any test module imports `app`, so the module-level `settings`
(and `app.main.app`) use in-memory databases and never write into the repo.
"""

import os

os.environ.setdefault("LEDGER_DB_PATH", ":memory:")
os.environ.setdefault("MEMORY_DB_PATH", ":memory:")
os.environ.setdefault("AUTH_DB_PATH", ":memory:")
os.environ.setdefault("HISTORY_DB_PATH", ":memory:")
os.environ.setdefault("PLANS_DB_PATH", ":memory:")
# A Clerk key in a local .env would turn password login off, which most tests use.
os.environ.setdefault("CLERK_SECRET_KEY", "")
# A local .env with live providers must not make the tests call (and pay for) them.
os.environ.setdefault("STT_PROVIDER", "mock")
os.environ.setdefault("TTS_PROVIDER", "mock")
os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("FALLBACK_LLM_PROVIDER", "mock")
# Do not make every spoken test turn sit through the thinking pause.
os.environ.setdefault("TURN_WAIT_MS", "0")
os.environ.setdefault("UNFINISHED_WAIT_MS", "2000")
