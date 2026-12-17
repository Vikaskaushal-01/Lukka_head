"""WebSocket gateway.

Connect:   ws(s)://host/ws?token=<access token>
Client ->  {"op": "subscribe",   "topic": "channel:<id>" | "community:<id>"}
           {"op": "unsubscribe", "topic": "..."}
           {"op": "typing",      "channel_id": "<id>"}
           {"op": "ping"}
Server ->  {"topic": ..., "event": ..., "data": ...}   (events)
           {"op": "ready" | "subscribed" | "unsubscribed" | "pong" | "error", ...}
"""

import uuid

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.api.deps import channel_with_access, require_role, user_from_access_token
from app.core import database
from app.models import Community, User
from app.realtime.hub import hub
from app.schemas.user import UserPublic

router = APIRouter()

MAX_TOPICS_PER_SOCKET = 200


async def _authorize_topic(user: User, topic: str) -> bool:
    kind, _, raw_id = topic.partition(":")
    try:
        target_id = uuid.UUID(raw_id)
    except ValueError:
        return False
    async with database.SessionLocal() as session:
        try:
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

    try:
        while True:
            msg = await ws.receive_json()
            op = msg.get("op") if isinstance(msg, dict) else None
            if op == "ping":
                await ws.send_json({"op": "pong"})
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
