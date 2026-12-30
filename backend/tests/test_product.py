import asyncio
import json

import websockets
from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models import Community, Invite, Membership, User
from app.models.base import utcnow
from app.realtime import discord_gateway
from tests.conftest import h, register


async def private_community(client, owner):
    r = await client.post(
        "/api/communities", headers=h(owner), json={"name": "Secret Lab", "is_public": False}
    )
    return r.json()


async def test_invites_open_private_communities(client):
    owner, friend, late = [await register(client, n) for n in ("owner", "friend", "late")]
    await private_community(client, owner)
    made = await client.post(
        "/api/communities/secret-lab/invites", headers=h(owner), json={"max_uses": 1}
    )
    url = f"/api/invites/{made.json()['code']}"
    assert (await client.get(url, headers=h(friend))).json()["name"] == "Secret Lab"
    joined = (await client.post(f"{url}/accept", headers=h(friend))).json()
    assert joined["my_role"] == "member" and joined["member_count"] == 2
    assert (await client.post(f"{url}/accept", headers=h(late))).status_code == 404  # used up
    assert (
        await client.post("/api/communities/secret-lab/invites", headers=h(friend), json={})
    ).status_code == 403

    made = await client.post("/api/communities/secret-lab/invites", headers=h(owner), json={})
    async with SessionLocal() as session:
        invite = await session.get(Invite, made.json()["code"])
        invite.expires_at = utcnow()
        await session.commit()
    expired = await client.post(f"/api/invites/{made.json()['code']}/accept", headers=h(late))
    assert expired.status_code == 404


async def test_password_change_signs_out_other_devices(client):
    ada = await register(client, "ada")
    old_cookie = client.cookies["devnex_refresh"]
    body = {"current_password": "wrong", "new_password": "new-s3cret"}
    assert (await client.post("/api/auth/password", headers=h(ada), json=body)).status_code == 403
    body["current_password"] = "s3cret-pass"
    assert (await client.post("/api/auth/password", headers=h(ada), json=body)).status_code == 200
    assert (await client.post("/api/auth/refresh")).status_code == 200  # this device
    client.cookies.clear()
    stale = await client.post(
        "/api/auth/refresh", headers={"Cookie": f"devnex_refresh={old_cookie}"}
    )
    assert stale.status_code == 401


async def test_account_deletion(client):
    owner, friend = await register(client, "owner"), await register(client, "friend")
    await private_community(client, owner)
    await client.post("/api/communities", headers=h(owner), json={"name": "Open"})
    await client.post("/api/communities/open/join", headers=h(friend))
    await client.post("/api/communities/open/repos", headers=h(owner), json={"name": "app"})
    await client.post(
        "/api/communities/open/repos/app/issues", headers=h(owner), json={"title": "Bug"}
    )

    async def remove():
        return await client.post(
            "/api/auth/delete-account", headers=h(owner), json={"password": "s3cret-pass"}
        )

    refused = await remove()
    assert refused.status_code == 409 and "Open" in refused.json()["detail"]
    friend_id = (await client.get("/api/users/me", headers=h(friend))).json()["id"]
    moved = await client.post(
        "/api/communities/open/transfer", headers=h(owner), json={"user_id": friend_id}
    )
    assert moved.json()["my_role"] == "admin"
    assert (await remove()).status_code == 204

    assert (await client.get("/api/users/me", headers=h(owner))).status_code == 401
    assert (await client.get("/api/users/owner", headers=h(friend))).status_code == 404
    issue = (await client.get("/api/communities/open/repos/app/issues/1", headers=h(friend))).json()
    assert issue["author"]["display_name"] == "Deleted user"
    async with SessionLocal() as session:
        assert await session.scalar(select(func.count()).select_from(Community)) == 1
        assert await session.scalar(select(func.count()).select_from(Membership)) == 1
        assert await session.scalar(select(Community.member_count)) == 1
        assert await session.scalar(select(User).where(User.email == "owner@example.com")) is None
    await register(client, "owner")  # the name is free again

    assert (await client.delete("/api/communities/open", headers=h(friend))).status_code == 204


async def test_repeated_failed_logins_are_blocked(client):
    await register(client, "ada")

    async def login(password):
        body = {"login": "ada", "password": password}
        return (await client.post("/api/auth/login", json=body)).status_code

    assert {await login("nope") for _ in range(20)} == {401}
    assert await login("s3cret-pass") == 429


async def test_security_headers(client):
    headers = (await client.get("/api/health")).headers
    assert headers["x-frame-options"] == "DENY" and headers["x-content-type-options"] == "nosniff"


async def test_gateway_logs_in_beats_and_delivers(monkeypatch):
    """Against a local server that speaks Discord's gateway protocol."""
    received, events = [], asyncio.Queue()

    async def server(ws):
        await ws.send(json.dumps({"op": 10, "d": {"heartbeat_interval": 50}}))
        async for raw in ws:
            msg = json.loads(raw)
            received.append(msg)
            if msg["op"] == 1:
                await ws.send(json.dumps({"op": 11}))
            elif msg["op"] == 2:
                await ws.send(json.dumps({"op": 0, "s": 1, "t": "READY", "d": {}}))
                await ws.send(json.dumps({"op": 0, "s": 2, "t": "MESSAGE_CREATE", "d": {"x": 1}}))

    async def on_event(kind, data):
        await events.put((kind, data))

    monkeypatch.setattr(discord_gateway, "handle_event", on_event)
    monkeypatch.setattr(settings, "discord_bot_token", "bot-token")
    async with websockets.serve(server, "127.0.0.1", 0) as srv:
        port = srv.sockets[0].getsockname()[1]
        monkeypatch.setattr(discord_gateway, "URL", f"ws://127.0.0.1:{port}")
        gateway = discord_gateway.DiscordGateway()
        gateway.start()
        assert (await asyncio.wait_for(events.get(), 5))[0] == "READY"
        assert await asyncio.wait_for(events.get(), 5) == ("MESSAGE_CREATE", {"x": 1})
        await asyncio.sleep(0.2)
        await gateway.stop()
    identify = next(m for m in received if m["op"] == 2)
    assert identify["d"]["token"] == "bot-token"
    beats = [m["d"] for m in received if m["op"] == 1]
    assert len(beats) >= 2 and beats[-1] == 2
