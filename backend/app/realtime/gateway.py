"""WebSocket gateway.

Connect:   ws(s)://host/ws?token=<access token>
Client ->  {"op": "subscribe",   "topic": "channel:<id>" | "community:<id>"
                                    | "discord:<server id>:<channel id>"}
           {"op": "unsubscribe", "topic": "..."}
           {"op": "typing",      "channel_id": "<id>"}
           {"op": "ping"}
           {"op": "voice.join",   "channel_id": "<id>"}
           {"op": "voice.signal", "to": "<peer id>", "data": {...}}
           {"op": "voice.leave"}
Server ->  {"topic": ..., "event": ..., "data": ...}   (events)
           {"op": "ready" | "subscribed" | "unsubscribed" | "pong" | "error", ...}
"""

import json
import uuid

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.api.deps import channel_with_access, require_role, user_from_access_token
from app.core import database
from app.core.config import settings
from app.models import ChannelKind, Community, Provider, User
from app.realtime import voice
from app.realtime.hub import hub
from app.schemas.user import UserPublic
from app.services import discord, oauth
from app.services.integrations import IntegrationError

router = APIRouter()

MAX_TOPICS_PER_SOCKET = 200


async def _authorize_discord(user: User, raw: str) -> bool:
    guild_id, _, channel_id = raw.partition(":")
    if not (discord.SNOWFLAKE.fullmatch(guild_id) and discord.SNOWFLAKE.fullmatch(channel_id)):
        return False
    async with database.SessionLocal() as session:
        account = await oauth.get_account(session, user, Provider.DISCORD)
    if account is None:
        return False
    try:
        await discord.authorize(account, guild_id, channel_id, discord.READ)
    except IntegrationError:
        return False
    return True


async def _authorize_topic(user: User, topic: str) -> bool:
    kind, _, raw_id = topic.partition(":")
    if kind == "discord":
        return await _authorize_discord(user, raw_id)
    try:
        target_id = uuid.UUID(raw_id)
    except ValueError:
        return False
    async with database.SessionLocal() as session:
        try:
            if kind == "user":
                return target_id == user.id
            if kind == "channel":
                await channel_with_access(session, target_id, user)
                return True
            if kind == "community":
                community = await session.get(Community, target_id)
                if community is None:
                    return False
                await require_role(session, community, user)
                return True
        except HTTPException:
            return False
    return False


class _Call:
    """This socket's place in a voice channel."""

    def __init__(self, ws: WebSocket, user: User, public_user: dict) -> None:
        self.ws, self.user, self.public_user = ws, user, public_user
        self.peer_id = uuid.uuid4().hex
        self.channel_id: str | None = None
        self.community_id: uuid.UUID | None = None

    @property
    def active(self) -> bool:
        # The subscription goes away when someone is removed from the community.
        return bool(self.channel_id) and voice.topic(self.channel_id) in hub.topics_of(self.ws)

    async def _event(self, event: str, data: dict) -> None:
        await self.ws.send_json({"topic": "voice", "event": event, "data": data})

    async def join(self, raw_id: object) -> None:
        await self.leave()
        async with database.SessionLocal() as session:
            try:
                channel, _ = await channel_with_access(session, uuid.UUID(str(raw_id)), self.user)
            except (HTTPException, ValueError):
                channel = None
        if channel is None or channel.kind != ChannelKind.VOICE:
            await self._event("failed", {"error": "You can't join this voice channel"})
            return
        channel_id = str(channel.id)
        if len(await voice.peers(channel_id)) >= voice.MAX_PEERS:
            error = f"This voice channel is full ({voice.MAX_PEERS} people)"
            await self._event("failed", {"error": error})
            return
        self.channel_id, self.community_id = channel_id, channel.community_id
        hub.subscribe(self.ws, f"peer:{self.peer_id}")
        hub.subscribe(self.ws, voice.topic(channel_id))
        await voice.touch(channel_id, self.peer_id, self.public_user)
        # Read after registering: of two people joining at once, at least one sees the other.
        others = [p for p in await voice.peers(channel_id) if p["peer_id"] != self.peer_id]
        ready = {"channel_id": channel_id, "peer_id": self.peer_id, "peers": others}
        await self._event("ready", ready | {"ice_servers": settings.ice_servers})
        await voice.announce(self.community_id, channel_id)

    async def signal(self, to: object, data: object) -> None:
        if not self.active or not isinstance(to, str) or len(json.dumps(data)) > 64_000:
            return
        # Peer ids are random and only shown inside the call, so they can't be guessed.
        message = {
            "channel_id": self.channel_id,
            "from": self.peer_id,
            "user": self.public_user,
            "data": data,
        }
        await hub.publish(f"peer:{to}", "signal", message)

    async def beat(self) -> None:
        if self.active:
            await voice.touch(self.channel_id, self.peer_id, self.public_user)

    async def leave(self) -> None:
        if self.channel_id is None:
            return
        channel_id, self.channel_id = self.channel_id, None
        hub.unsubscribe(self.ws, voice.topic(channel_id))
        hub.unsubscribe(self.ws, f"peer:{self.peer_id}")
        await voice.leave(self.community_id, channel_id, self.peer_id)


@router.websocket("/ws")
async def gateway(ws: WebSocket, token: str = "") -> None:
    async with database.SessionLocal() as session:
        user = await user_from_access_token(session, token) if token else None
    if user is None:
        await ws.close(code=4401, reason="unauthorized")
        return

    await ws.accept()
    hub.subscribe(ws, f"user:{user.id}")
    public_user = UserPublic.model_validate(user).model_dump(mode="json")
    await ws.send_json({"op": "ready", "user": public_user})
    call = _Call(ws, user, public_user)

    try:
        while True:
            msg = await ws.receive_json()
            op = msg.get("op") if isinstance(msg, dict) else None
            if op == "ping":
                await ws.send_json({"op": "pong"})
                await call.beat()
            elif op == "voice.join":
                await call.join(msg.get("channel_id"))
            elif op == "voice.signal":
                await call.signal(msg.get("to"), msg.get("data"))
            elif op == "voice.leave":
                await call.leave()
            elif op == "subscribe":
                topic = str(msg.get("topic", ""))
                if len(hub.topics_of(ws)) >= MAX_TOPICS_PER_SOCKET:
                    await ws.send_json({"op": "error", "error": "too many subscriptions"})
                elif await _authorize_topic(user, topic):
                    hub.subscribe(ws, topic)
                    await ws.send_json({"op": "subscribed", "topic": topic})
                else:
                    await ws.send_json({"op": "error", "error": "forbidden", "topic": topic})
            elif op == "unsubscribe":
                topic = str(msg.get("topic", ""))
                hub.unsubscribe(ws, topic)
                await ws.send_json({"op": "unsubscribed", "topic": topic})
            elif op == "typing":
                topic = f"channel:{msg.get('channel_id')}"
                # Only allowed on channels the socket already passed authorization for.
                if topic in hub.topics_of(ws):
                    await hub.publish(topic, "typing", {"user": public_user})
            else:
                await ws.send_json({"op": "error", "error": "unknown op"})
    except (WebSocketDisconnect, ValueError, RuntimeError):
        pass
    finally:
        hub.drop(ws)
        await call.leave()
