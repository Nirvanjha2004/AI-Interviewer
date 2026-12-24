"""Phase 5: automated agent eval harness (simulated candidates, judges, CI gate)."""
from __future__ import annotations

import sys
from pathlib import Path

# The harness drives the real backend code in-process, so make `import app...` work from the repo root.
_BACKEND = Path(__file__).resolve().parent.parent / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))
