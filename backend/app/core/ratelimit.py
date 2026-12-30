"""Fixed-window rate limits. Shared through Redis when it is configured, else per process."""

import time

from fastapi import HTTPException, status

from app.realtime.hub import hub

_local: dict[str, tuple[float, int]] = {}


def reset() -> None:
    _local.clear()


def _window_key(key: str, window: int) -> str:
    return f"devnex-limit:{key}:{int(time.time() // window)}"


def _too_many(window: int) -> HTTPException:
    retry = window - int(time.time() % window)
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        "Too many attempts, try again later",
        headers={"Retry-After": str(retry)},
    )


async def check(key: str, limit: int, window: int) -> None:
    """Raise if the limit is already used up, without counting this call."""
    name = _window_key(key, window)
    if hub.redis is not None:
        used = int(await hub.redis.get(name) or 0)
    else:
        used = _local.get(name, (0.0, 0))[1]
    if used >= limit:
        raise _too_many(window)


async def hit(key: str, limit: int, window: int) -> None:
    """Count this call and raise once there are more than `limit` in `window` seconds."""
    name = _window_key(key, window)
    if hub.redis is not None:
        async with hub.redis.pipeline() as pipe:
            pipe.incr(name)
            pipe.expire(name, window)
            used = (await pipe.execute())[0]
    else:
        now = time.time()
        if len(_local) > 10_000:
            for old in [k for k, (expires, _) in _local.items() if expires < now]:
                del _local[old]
        used = _local.get(name, (0.0, 0))[1] + 1
        _local[name] = (now + window, used)
    if used > limit:
        raise _too_many(window)
