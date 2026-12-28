from __future__ import annotations

import asyncio
import socket
from typing import Optional

import uvicorn

from app.config import Settings
from app.main import create_app


class EvalServer:
    """Runs the real FastAPI app (real WebSocket, state machine, scorer, gateway, memory) in-process."""

    def __init__(self, cfg: Settings) -> None:
        self.cfg = cfg
        self.port = 0
        self._server: Optional[uvicorn.Server] = None
        self._task: Optional[asyncio.Task] = None

    @property
    def http_base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def ws_base(self) -> str:
        return f"ws://127.0.0.1:{self.port}"

    async def start(self) -> None:
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))  # free port picked by the OS
        self.port = sock.getsockname()[1]
        config = uvicorn.Config(create_app(self.cfg), log_level="warning", lifespan="on", ws_max_size=2**24)
        self._server = uvicorn.Server(config)
        self._task = asyncio.create_task(self._server.serve(sockets=[sock]))
        for _ in range(200):
            if self._server.started:
                return
            if self._task.done():
                self._task.result()
            await asyncio.sleep(0.05)
        raise RuntimeError("eval server did not start within 10s")

    async def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._task is not None:
            await asyncio.wait_for(self._task, timeout=10)


def ci_settings() -> Settings:
    """Tier 1: everything mocked, everything in memory, regardless of any local .env."""
    return Settings(
        stt_provider="mock",
        tts_provider="mock",
        llm_provider="mock",
        fallback_llm_provider="mock",
        ledger_db_path=":memory:",
        memory_db_path=":memory:",
        auth_db_path=":memory:",
        history_db_path=":memory:",
        memory_use_llm_judge=False,
        turn_wait_ms=0,  # no thinking pause for simulated candidates
        unfinished_wait_ms=2000,
        mock_tts_chunk_delay_s=0.004,  # ~4x faster than real time so 33 interviews fit in CI
    )
