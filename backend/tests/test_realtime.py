import asyncio

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from app.models import Base


def test_websocket_receives_new_messages():
    from app.core.database import engine

    async def reset():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(reset())

    with TestClient(app) as client:

        def reg(name):
            r = client.post(
                "/api/auth/register",
                json={"username": name, "email": f"{name}@x.dev", "password": "s3cret-pass"},
            )
            return r.json()["access_token"]

        alice, bob = reg("alice"), reg("bob")
        c = client.post(
            "/api/communities",
            headers={"Authorization": f"Bearer {alice}"},
            json={"name": "Realtime"},
        ).json()
        general = next(ch for ch in c["channels"] if ch["name"] == "general")

        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect("/ws?token=junk") as bad:
                bad.receive_json()
        assert exc.value.code == 4401

        with client.websocket_connect(f"/ws?token={bob}") as ws:
            assert ws.receive_json()["op"] == "ready"
            ws.send_json({"op": "subscribe", "topic": f"channel:{general['id']}"})
            assert ws.receive_json()["op"] == "error"  # bob isn't a member yet

            client.post(
                "/api/communities/realtime/join", headers={"Authorization": f"Bearer {bob}"}
            )
            ws.send_json({"op": "subscribe", "topic": f"channel:{general['id']}"})
            assert ws.receive_json() == {"op": "subscribed", "topic": f"channel:{general['id']}"}

            client.post(
                f"/api/channels/{general['id']}/messages",
                headers={"Authorization": f"Bearer {alice}"},
                json={"content": "hello bob"},
            )
            event = ws.receive_json()
            assert event["event"] == "message.created"
            assert event["data"]["content"] == "hello bob"
            assert event["data"]["author"]["username"] == "alice"


def _wait(ws, event):
    for _ in range(20):
        msg = ws.receive_json()
        if msg.get("event") == event:
            return msg["data"]
    raise AssertionError(f"{event} never came")


def test_voice_call_and_removal():
    from app.core.database import engine

    async def reset():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(reset())
    with TestClient(app) as client:

        def reg(name):
            r = client.post(
                "/api/auth/register",
                json={"username": name, "email": f"{name}@x.dev", "password": "s3cret-pass"},
            ).json()
            return r["access_token"], r["user"]["id"]

        (alice, _), (bob, bob_id) = reg("alice"), reg("bob")
        as_alice = {"Authorization": f"Bearer {alice}"}
        c = client.post("/api/communities", headers=as_alice, json={"name": "Calls"}).json()
        lounge = next(ch["id"] for ch in c["channels"] if ch["kind"] == "voice")
        general = next(ch["id"] for ch in c["channels"] if ch["name"] == "general")
        join = {"op": "voice.join", "channel_id": lounge}

        with (
            client.websocket_connect(f"/ws?token={alice}") as a,
            client.websocket_connect(f"/ws?token={bob}") as b,
        ):
            a.send_json(join)
            ready_a = _wait(a, "ready")
            assert ready_a["peers"] == []
            b.send_json(join)
            assert "can't join" in _wait(b, "failed")["error"]  # not a member

            client.post("/api/communities/calls/join", headers={"Authorization": f"Bearer {bob}"})
            b.send_json(join | {"channel_id": general})
            _wait(b, "failed")  # not a voice channel
            b.send_json(join)
            ready_b = _wait(b, "ready")
            assert [p["user"]["username"] for p in ready_b["peers"]] == ["alice"]

            b.send_json({"op": "voice.signal", "to": ready_a["peer_id"], "data": {"sdp": "x"}})
            signal = _wait(a, "signal")
            assert signal["from"] == ready_b["peer_id"] and signal["data"] == {"sdp": "x"}
            roster = client.get("/api/communities/calls/voice", headers=as_alice).json()
            assert {u["username"] for u in roster[lounge]} == {"alice", "bob"}

            # Removing bob ends his call and his live updates right away.
            b.send_json({"op": "subscribe", "topic": f"channel:{general}"})
            client.delete(f"/api/communities/calls/members/{bob_id}", headers=as_alice)
            assert _wait(a, "voice.left")["peer_id"] == ready_b["peer_id"]
            assert _wait(b, "community.left") == {"slug": "calls"}
            b.send_json({"op": "voice.signal", "to": ready_a["peer_id"], "data": {"sdp": "y"}})
            client.post(
                f"/api/channels/{general}/messages", headers=as_alice, json={"content": "psst"}
            )
            b.send_json({"op": "ping"})
            assert b.receive_json() == {"op": "pong"}
            a.send_json({"op": "voice.leave"})
        roster = client.get("/api/communities/calls/voice", headers=as_alice).json()
        assert roster[lounge] == []
