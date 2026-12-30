"""Who is in which voice channel.

Audio and screens go straight between browsers (WebRTC). The server only introduces them and
passes their connection messages along. Every browser sends to every other one, so rooms are
capped; larger rooms would need a media server.
"""

import json
import time
import uuid

from app.realtime.hub import hub

MAX_PEERS = 8
STALE_AFTER = 70  # browsers check in every 25 seconds

_local: dict[str, dict[str, str]] = {}


def topic(channel_id: str) -> str:
    return f"voice:{channel_id}"


def _key(channel_id: str) -> str:
    return f"devnex-voice:{channel_id}"


async def touch(channel_id: str, peer_id: str, user: dict) -> None:
    entry = json.dumps({"user": user, "seen": time.time()})
    if hub.redis is not None:
        async with hub.redis.pipeline() as pipe:
            pipe.hset(_key(channel_id), peer_id, entry)
            pipe.expire(_key(channel_id), STALE_AFTER * 2)
            await pipe.execute()
    else:
        _local.setdefault(channel_id, {})[peer_id] = entry


async def _remove(channel_id: str, peer_id: str) -> None:
    if hub.redis is not None:
        await hub.redis.hdel(_key(channel_id), peer_id)
    else:
        room = _local.get(channel_id, {})
        room.pop(peer_id, None)
        if not room:
            _local.pop(channel_id, None)


async def peers(channel_id: str) -> list[dict]:
    if hub.redis is not None:
        raw = await hub.redis.hgetall(_key(channel_id))
        entries = {k.decode(): json.loads(v) for k, v in raw.items()}
    else:
        entries = {k: json.loads(v) for k, v in _local.get(channel_id, {}).items()}
    fresh = time.time() - STALE_AFTER
    return [{"peer_id": k, "user": e["user"]} for k, e in entries.items() if e["seen"] > fresh]


async def announce(community_id: uuid.UUID | str, channel_id: str) -> None:
    users = [p["user"] for p in await peers(channel_id)]
    data = {"channel_id": channel_id, "users": users}
    await hub.publish(f"community:{community_id}", "voice.roster", data)


async def leave(community_id: uuid.UUID | str, channel_id: str, peer_id: str) -> None:
    await _remove(channel_id, peer_id)
    await hub.publish(topic(channel_id), "voice.left", {"peer_id": peer_id})
    await announce(community_id, channel_id)


async def remove_user(community_id: uuid.UUID, channel_ids: list[str], user_id: str) -> None:
    for channel_id in channel_ids:
        for peer in await peers(channel_id):
            if peer["user"]["id"] == user_id:
                await leave(community_id, channel_id, peer["peer_id"])
