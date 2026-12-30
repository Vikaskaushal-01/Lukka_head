"""Listens to Discord so dashboards update the moment something happens.

Browsers are only told *that* a channel changed. They then refetch it through the API, which
checks the user's Discord permissions, so no message content is ever pushed. That also means
no privileged gateway intent is needed. If this connection is down, dashboards still poll.

Every API process keeps its own connection and serves its own sockets. Discord requires
sharding above 2,500 servers, which this does not do.
"""

import asyncio
import json
import logging
import random
import sys

import websockets

from app.core.config import settings
from app.realtime.hub import hub
from app.services import discord

log = logging.getLogger(__name__)

URL = "wss://gateway.discord.gg/?v=10&encoding=json"
# guilds, messages, reactions, scheduled events, poll votes
INTENTS = 1 << 0 | 1 << 9 | 1 << 10 | 1 << 16 | 1 << 24
FATAL_CODES = {4004, 4010, 4011, 4012, 4013, 4014}


def topic(guild_id: str, channel_id: str) -> str:
    return f"discord:{guild_id}:{channel_id}"


async def handle_event(kind: str, data: dict) -> None:
    guild_id = data.get("guild_id")
    if kind.startswith("MESSAGE_") and guild_id:
        discord.forget_messages(data["channel_id"])
        await hub.publish_local(topic(guild_id, data["channel_id"]), "discord.changed", None)
    elif kind in ("GUILD_CREATE", "GUILD_DELETE", "GUILD_UPDATE"):
        discord.forget_guild(data["id"])
    elif kind.startswith(("CHANNEL_", "THREAD_", "GUILD_ROLE_", "GUILD_SCHEDULED_EVENT_")):
        if guild_id:
            discord.forget_guild(guild_id)


class DiscordGateway:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        if settings.discord_bot_token:
            self._task = asyncio.create_task(self._run(), name="discord-gateway")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def _run(self) -> None:
        delay = 5.0
        while True:
            started = asyncio.get_running_loop().time()
            try:
                await self._session()
            except websockets.ConnectionClosed as exc:
                code = exc.rcvd.code if exc.rcvd else None
                if code in FATAL_CODES:
                    log.error("Discord refused the bot (code %s); live updates are off", code)
                    return
                log.info("Discord gateway closed (code %s), reconnecting", code)
            except Exception:
                log.exception("Discord gateway failed, reconnecting")
            # A session that lasted was healthy, so start the backoff over.
            if asyncio.get_running_loop().time() - started > 60:
                delay = 5.0
            await asyncio.sleep(delay + random.random())
            # Discord allows 1000 logins a day.
            delay = min(delay * 2, 300)

    async def _session(self) -> None:
        async with websockets.connect(URL, max_size=32 * 1024 * 1024) as ws:
            hello = json.loads(await ws.recv())
            seq: int | None = None
            acked = True

            async def heartbeat() -> None:
                nonlocal acked
                interval = hello["d"]["heartbeat_interval"] / 1000
                await asyncio.sleep(interval * random.random())
                while True:
                    if not acked:  # dead connection that never closed
                        await ws.close(4000)
                        return
                    acked = False
                    await ws.send(json.dumps({"op": 1, "d": seq}))
                    await asyncio.sleep(interval)

            beat = asyncio.create_task(heartbeat())
            try:
                identify = {
                    "token": settings.discord_bot_token,
                    "intents": INTENTS,
                    "properties": {"os": sys.platform, "browser": "devnex", "device": "devnex"},
                }
                await ws.send(json.dumps({"op": 2, "d": identify}))
                async for raw in ws:
                    msg = json.loads(raw)
                    if msg["op"] == 0:
                        seq = msg["s"]
                        if msg["t"] == "READY":
                            log.info("Discord gateway connected")
                        try:
                            await handle_event(msg["t"], msg["d"])
                        except Exception:
                            log.exception("Could not handle Discord event %s", msg["t"])
                    elif msg["op"] == 1:
                        await ws.send(json.dumps({"op": 1, "d": seq}))
                    elif msg["op"] == 11:
                        acked = True
                    elif msg["op"] in (7, 9):  # asked to reconnect / session is invalid
                        return
            finally:
                beat.cancel()
                await asyncio.gather(beat, return_exceptions=True)


gateway = DiscordGateway()
