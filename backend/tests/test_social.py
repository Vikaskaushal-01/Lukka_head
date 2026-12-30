import re

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models import Upload
from app.services import email
from tests.conftest import h, register

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50


async def me_id(client, auth) -> str:
    return (await client.get("/api/users/me", headers=h(auth))).json()["id"]


async def unread(client, auth) -> dict:
    return (await client.get("/api/unread", headers=h(auth))).json()


async def community(client, owner, *members) -> dict:
    c = (await client.post("/api/communities", headers=h(owner), json={"name": "Crew"})).json()
    for m in members:
        await client.post("/api/communities/crew/join", headers=h(m))
    return next(ch["id"] for ch in c["channels"] if ch["name"] == "general")


async def say(client, auth, channel, **body):
    return await client.post(f"/api/channels/{channel}/messages", headers=h(auth), json=body)


# ------------------------------------------------------------------------- email


@pytest.fixture
def inbox(monkeypatch):
    sent = []

    async def send(to, subject, text):
        sent.append((to, re.search(r"#(\S+)", text)[1]))

    monkeypatch.setattr(email, "send", send)
    return sent


async def test_password_reset(client, inbox):
    await register(client, "ada")
    inbox.clear()
    for address in ("ada@example.com", "nobody@example.com"):
        r = await client.post("/api/auth/forgot", json={"email": address})
        assert r.status_code == 204  # the same answer either way
    assert [to for to, _ in inbox] == ["ada@example.com"]
    body = {"token": inbox[0][1], "password": "brand-new-pass"}
    assert (await client.post("/api/auth/reset", json=body)).status_code == 200
    assert (await client.post("/api/auth/reset", json=body)).status_code == 400  # works once
    for password, code in (("s3cret-pass", 401), ("brand-new-pass", 200)):
        r = await client.post("/api/auth/login", json={"login": "ada", "password": password})
        assert r.status_code == code


async def test_email_verification(client, inbox):
    ada = await register(client, "ada")
    assert not (await client.get("/api/users/me", headers=h(ada))).json()["email_verified"]
    token = inbox[0][1]
    wrong_kind = await client.post(
        "/api/auth/reset", json={"token": token, "password": "brand-new-pass"}
    )
    assert wrong_kind.status_code == 400
    assert (await client.post("/api/auth/verify", json={"token": token})).status_code == 204
    assert (await client.get("/api/users/me", headers=h(ada))).json()["email_verified"]


async def test_email_goes_out_over_smtp(monkeypatch):
    sent = []

    class Smtp:
        def __init__(self, host, port, timeout):
            self.log = [host, port]

        def __enter__(self):
            return self

        def __exit__(self, *_):
            sent.append(self.log)

        def starttls(self, context):
            self.log.append("tls")

        def login(self, user, password):
            self.log.append(user)

        def send_message(self, message):
            self.log += [message["To"], message.get_content().strip()]

    monkeypatch.setattr(email.smtplib, "SMTP", Smtp)
    for name, value in {"host": "mail", "username": "me", "password": "x"}.items():
        monkeypatch.setattr(settings, f"smtp_{name}", value)
    monkeypatch.setattr(settings, "email_from", "DevNex <hi@example.com>")
    await email.send("ada@example.com", "Hi", "Hello")
    assert sent == [["mail", 587, "tls", "me", "ada@example.com", "Hello"]]


# ------------------------------------------------------------------------- files


async def test_files_in_messages(client):
    ada, bob = await register(client, "ada"), await register(client, "bob")
    general = await community(client, ada, bob)

    async def upload(name, data):
        return await client.post("/api/uploads", headers=h(ada), files={"file": (name, data)})

    image = (await upload("cat.png", PNG)).json()
    page = (await upload("x.png", b"<script>alert(1)</script>")).json()
    assert image["content_type"] == "image/png"
    assert page["content_type"] == "application/octet-stream"  # judged by content, not by name
    assert (await upload("big.bin", b"0" * (8 * 1024 * 1024 + 1))).status_code == 413

    stolen = await say(client, bob, general, upload_ids=[image["id"]])
    assert stolen.status_code == 404
    sent = await say(client, ada, general, upload_ids=[image["id"], page["id"]])
    assert sent.status_code == 201 and sent.json()["content"] == ""
    assert (await say(client, ada, general, upload_ids=[image["id"]])).status_code == 404  # used
    assert (await say(client, ada, general, content=" ")).status_code == 422

    listed = (await client.get(f"/api/channels/{general}/messages", headers=h(bob))).json()
    shown, saved = listed[0]["attachments"]
    got = await client.get(shown["url"])
    assert got.content == PNG and got.headers["content-disposition"].startswith("inline")
    assert (await client.get(saved["url"])).headers["content-disposition"].startswith("attachment")
    assert (await client.get(shown["url"][:-1] + "x")).status_code == 403

    await client.delete(f"/api/messages/{listed[0]['id']}", headers=h(ada))
    async with SessionLocal() as session:
        assert await session.scalar(select(func.count()).select_from(Upload)) == 0


# ------------------------------------------------------- direct messages, unread, blocks


async def test_direct_messages(client):
    ada, bob, eve = [await register(client, n) for n in ("ada", "bob", "eve")]

    async def start(auth, name):
        return await client.post("/api/direct", headers=h(auth), json={"username": name})

    channel = (await start(ada, "bob")).json()["channel_id"]
    assert (await start(bob, "ada")).json()["channel_id"] == channel  # one per pair
    assert (await start(ada, "ada")).status_code == 400
    assert (await client.get("/api/direct", headers=h(bob))).json() == []  # nothing said yet

    message = (await say(client, ada, channel, content="hi bob")).json()
    assert (await unread(client, bob))["direct"] == [channel]
    assert (await unread(client, ada))["direct"] == []
    talks = (await client.get("/api/direct", headers=h(bob))).json()
    assert talks[0]["user"]["username"] == "ada" and talks[0]["can_write"]
    await client.post(f"/api/channels/{channel}/read", headers=h(bob))
    assert (await unread(client, bob))["direct"] == []

    # Nobody else gets in, and neither person can touch the other's messages.
    for r in (
        await client.get(f"/api/channels/{channel}/messages", headers=h(eve)),
        await client.get(f"/api/direct/{channel}", headers=h(eve)),
        await say(client, eve, channel, content="me too"),
    ):
        assert r.status_code == 404
    gone = await client.delete(f"/api/messages/{message['id']}", headers=h(bob))
    assert gone.status_code == 403

    assert (await client.post("/api/users/ada/block", headers=h(bob))).status_code == 204
    assert (await client.get("/api/users/ada", headers=h(bob))).json()["is_blocked"]
    assert (await say(client, ada, channel, content="hello?")).status_code == 403
    assert (await say(client, bob, channel, content="bye")).status_code == 403
    assert (await client.post("/api/users/bob/follow", headers=h(ada))).status_code == 403
    await client.delete("/api/users/ada/block", headers=h(bob))
    assert (await say(client, ada, channel, content="hello?")).status_code == 201


async def test_notifications_and_unread(client):
    ada, bob, eve = [await register(client, n) for n in ("ada", "bob", "eve")]
    general = await community(client, ada, bob)

    async def inbox(auth):
        found = (await client.get("/api/notifications", headers=h(auth))).json()
        return [n["kind"] for n in found]

    # eve isn't a member and mail@bob.dev isn't a mention.
    first = await say(client, ada, general, content="@bob @eve @ada look, mail@bob.dev")
    assert await inbox(bob) == ["mention"] and await inbox(eve) == [] == await inbox(ada)
    await say(client, bob, general, content="on it", reply_to_id=first.json()["id"])
    assert await inbox(ada) == ["reply"]

    counts = await unread(client, bob)
    assert counts["channels"] == [general] and counts["notifications"] == 1
    await client.post(f"/api/channels/{general}/read", headers=h(bob))
    await client.post("/api/notifications/read", headers=h(bob))
    counts = await unread(client, bob)
    assert counts["channels"] == counts["communities"] == [] and counts["notifications"] == 0

    repos = "/api/communities/crew/repos"
    await client.post(repos, headers=h(ada), json={"name": "app"})
    issue = await client.post(f"{repos}/app/issues", headers=h(bob), json={"title": "Bug"})
    await say(client, ada, issue.json()["channel_id"], content="Which browser?")
    found = (await client.get("/api/notifications", headers=h(bob))).json()
    assert found[0]["kind"] == "issue"
    assert found[0]["data"]["link"] == "/c/crew/repos/app/issues/1"

    await client.post("/api/users/ada/block", headers=h(bob))
    await say(client, ada, general, content="@bob hey")
    assert len(await inbox(bob)) == 2
