"""Shared plumbing for calls to GitHub and Discord."""

import time
from typing import Any

import httpx

# Tests swap in an httpx.MockTransport.
transport: httpx.AsyncBaseTransport | None = None


class IntegrationError(Exception):
    """Turned into a JSON error response by the handler in app.main.

    Never use 401: the web app would take it as an expired DevNex session.
    409 means "connect or reconnect the account".
    """

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


async def request(service: str, method: str, url: str, **kwargs: Any) -> httpx.Response:
    timeout = kwargs.pop("timeout", 10)
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
            return await client.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        raise IntegrationError(f"Could not reach {service}, try again") from exc


class TTLCache:
    """Small in-process cache that keeps us clear of provider rate limits."""

    def __init__(self, ttl: float, max_size: int = 2000) -> None:
        self._ttl = ttl
        self._max_size = max_size
        self._items: dict[Any, tuple[float, Any]] = {}

    def get(self, key: Any) -> Any | None:
        expires, value = self._items.get(key, (0.0, None))
        return value if expires > time.monotonic() else None

    def set(self, key: Any, value: Any) -> None:
        now = time.monotonic()
        if len(self._items) >= self._max_size:
            self._items = {k: v for k, v in self._items.items() if v[0] > now}
            if len(self._items) >= self._max_size:
                self._items.clear()
        self._items[key] = (now + self._ttl, value)

    def pop(self, key: Any) -> None:
        self._items.pop(key, None)

    def clear(self) -> None:
        self._items.clear()
