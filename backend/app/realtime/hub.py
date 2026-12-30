"""Real-time fan-out.

Each API process keeps its own WebSocket connections. Events are published to
Redis and every process forwards them to its local subscribers, so the API can
scale horizontally. Without Redis (local dev / tests) events are delivered
in-process.

Topics:
    channel:<uuid>     messages, edits, deletes, typing in a channel
    community:<uuid>   activity feed, channel changes, member changes
    user:<uuid>        personal notifications
    voice:<uuid>       people joining and leaving a call
    peer:<id>          call setup messages for one browser
"""

import asyncio
import json
import logging
from collections import defaultdict
from typing import Any

from fastapi import WebSocket
from redis.asyncio import Redis

log = logging.getLogger(__name__)
PREFIX = "devnex:"


class Hub:
    def __init__(self) -> None:
        self._topics: dict[str, set[WebSocket]] = defaultdict(set)
        self._by_socket: dict[WebSocket, set[str]] = defaultdict(set)
        self._redis: Redis | None = None
        self._listener: asyncio.Task | None = None

    async def start(self, redis_url: str | None, *, required: bool = False) -> None:
        if not redis_url:
            log.info("Realtime hub running in-process (no Redis configured)")
            return
        redis = Redis.from_url(redis_url)
        try:
            await redis.ping()
        except Exception:
            await redis.aclose()
            if required:
                raise
            log.warning("Redis unreachable at %s, realtime hub running in-process", redis_url)
            return
        self._redis = redis
        self._listener = asyncio.create_task(self._listen(), name="realtime-listener")

    @property
    def redis(self) -> Redis | None:
        return self._redis

    async def stop(self) -> None:
        if self._listener:
            self._listener.cancel()
            try:
                await self._listener
            except asyncio.CancelledError:
                pass
        if self._redis:
            await self._redis.aclose()
        self._redis = None
        self._listener = None

    # ------------------------------------------------------------- subscriptions

    def subscribe(self, ws: WebSocket, topic: str) -> None:
        self._topics[topic].add(ws)
        self._by_socket[ws].add(topic)

    def unsubscribe(self, ws: WebSocket, topic: str) -> None:
        self._topics.get(topic, set()).discard(ws)
        if not self._topics.get(topic):
            self._topics.pop(topic, None)
        self._by_socket.get(ws, set()).discard(topic)

    def topics_of(self, ws: WebSocket) -> set[str]:
        return self._by_socket.get(ws, set())

    def drop(self, ws: WebSocket) -> None:
        for topic in list(self._by_socket.pop(ws, ())):
            self._topics.get(topic, set()).discard(ws)
            if not self._topics.get(topic):
                self._topics.pop(topic, None)

    # ------------------------------------------------------------------ publish

    async def publish(self, topic: str, event: str, data: Any) -> None:
        payload = json.dumps({"topic": topic, "event": event, "data": data}, default=str)
        if self._redis is not None:
            await self._redis.publish(PREFIX + topic, payload)
        else:
            await self._dispatch(topic, payload)

    async def revoke(self, user_id: str, topics: list[str]) -> None:
        """Unsubscribe all of a user's sockets, on every process."""
        payload = json.dumps({"revoke": topics})
        if self._redis is not None:
            await self._redis.publish(f"{PREFIX}user:{user_id}", payload)
        else:
            await self._dispatch(f"user:{user_id}", payload)

    async def publish_local(self, topic: str, event: str, data: Any) -> None:
        """For events every API process receives by itself."""
        await self._dispatch(topic, json.dumps({"topic": topic, "event": event, "data": data}))

    async def _dispatch(self, topic: str, payload: str) -> None:
        sockets = list(self._topics.get(topic, ()))
        if not sockets:
            return
        if payload.startswith('{"revoke"'):
            for ws in sockets:
                for revoked in json.loads(payload)["revoke"]:
                    self.unsubscribe(ws, revoked)
            return
        results = await asyncio.gather(
            *(ws.send_text(payload) for ws in sockets), return_exceptions=True
        )
        for ws, result in zip(sockets, results, strict=True):
            if isinstance(result, Exception):
                self.drop(ws)

    async def _listen(self) -> None:
        assert self._redis is not None
        while True:
            try:
                pubsub = self._redis.pubsub()
                await pubsub.psubscribe(PREFIX + "*")
                async for msg in pubsub.listen():
                    if msg.get("type") != "pmessage":
                        continue
                    channel = msg["channel"]
                    data = msg["data"]
                    topic = (channel.decode() if isinstance(channel, bytes) else channel)[
                        len(PREFIX) :
                    ]
                    payload = data.decode() if isinstance(data, bytes) else data
                    await self._dispatch(topic, payload)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Realtime listener crashed; reconnecting in 1s")
                await asyncio.sleep(1)


hub = Hub()
