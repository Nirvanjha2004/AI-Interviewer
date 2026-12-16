from __future__ import annotations

from typing import Optional

import httpx


class HttpClientPool:
    """Shared app-wide HTTP/2 connection pool saving 100-250ms of TLS handshakes per turn."""

    def __init__(
        self,
        max_connections: int = 100,
        max_keepalive_connections: int = 30,
        keepalive_expiry: float = 60.0,
        timeout_s: float = 15.0,
    ) -> None:
        self._limits = httpx.Limits(
            max_connections=max_connections,
            max_keepalive_connections=max_keepalive_connections,
            keepalive_expiry=keepalive_expiry,
        )
        self._timeout = httpx.Timeout(timeout_s, connect=3.0)
        self._client: Optional[httpx.AsyncClient] = None

    def get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                http2=True,
                limits=self._limits,
                timeout=self._timeout,
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
