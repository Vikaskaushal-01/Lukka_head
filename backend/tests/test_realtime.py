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
