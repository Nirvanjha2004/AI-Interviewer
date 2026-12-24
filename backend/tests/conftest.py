"""Shared test setup.

Runs before any test module imports `app`, so the module-level `settings`
(and `app.main.app`) use in-memory databases and never write into the repo.
"""

import os

os.environ.setdefault("LEDGER_DB_PATH", ":memory:")
os.environ.setdefault("MEMORY_DB_PATH", ":memory:")
os.environ.setdefault("AUTH_DB_PATH", ":memory:")
os.environ.setdefault("HISTORY_DB_PATH", ":memory:")
