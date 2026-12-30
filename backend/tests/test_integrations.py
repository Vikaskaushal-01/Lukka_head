import json
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models import ConnectedAccount
from app.models.base import utcnow
from app.realtime.discord_gateway import handle_event
from app.services import discord, integrations
from tests.conftest import h, register

GUILD = "100000000000000001"
OTHER_GUILD = "100000000000000002"
GENERAL = "200000000000000001"
SECRET = "200000000000000002"
NEWS = "200000000000000003"
THREAD = "200000000000000011"
HIDDEN_THREAD = "200000000000000012"
ALICE = "300000000000000001"
OWNER = "300000000000000009"
PERMS = (
    discord.READ
    | discord.SEND_MESSAGES
    | discord.SEND_IN_THREADS
    | discord.SEND_POLLS
    | discord.ATTACH_FILES
)
SHA = "a" * 40
VIEW_SEND_READ = discord.VIEW_CHANNEL | discord.SEND_MESSAGES | discord.READ_HISTORY


class Fake:
    """Stands in for github.com and discord.com."""

    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.discord_id = ALICE
        self.github_status = 200
        self.refreshes = 0
        self.merge_status = 200
        self.members = {ALICE: {"user": {"id": ALICE}, "roles": []}}

    @staticmethod
    def message(content):
        return {
            "id": "400000000000000001",
            "channel_id": GENERAL,
            "author": {"id": OWNER, "username": "bob", "avatar": None},
            "content": content,
            "mentions": [{"id": ALICE, "username": "alice_dc"}],
            "reactions": [{"emoji": {"id": None, "name": "🎉"}, "count": 2}],
            "timestamp": "2026-01-01T00:00:00+00:00",
        }

    def sent(self, method, path):
        return [r for r in self.calls if r.method == method and r.url.path == path]

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        path = req.url.path.removeprefix("/api/v10")
        if req.url.host == "github.com":
            return httpx.Response(200, json={"access_token": "gh-token"})
        if req.url.host == "api.github.com":
            return self.github(req, path)
        if path.endswith("/oauth2/token"):
            form = parse_qs(req.content.decode())
            if form["grant_type"] == ["refresh_token"]:
                self.refreshes += 1
            token = f"dc-token-{self.refreshes}"
            return httpx.Response(
                200, json={"access_token": token, "refresh_token": "r", "expires_in": 604800}
            )
        if path.endswith("/revoke"):
            return httpx.Response(200)
        return self.discord(req, path)

    def github(self, req, path):
        if req.method == "DELETE":
            return httpx.Response(204)
        assert req.headers["authorization"] == "Bearer gh-token"
        if path == "/user":
            return httpx.Response(200, json={"id": 1, "login": "Alice-GH", "avatar_url": None})
        if self.github_status != 200:
            return httpx.Response(self.github_status, json={})
        item = {
            "repository_url": "https://api.github.com/repos/alice/app",
            "number": 7,
            "title": "Bug",
            "html_url": "https://github.com/alice/app/issues/7",
            "updated_at": "2026-01-01T00:00:00Z",
        }
        if path == "/search/issues":
            return httpx.Response(200, json={"items": [item]})
        if path == "/repos/alice/app/issues":
            if req.method == "GET":
                return httpx.Response(200, json=[item])
            return httpx.Response(201, json=item | {"title": json.loads(req.content)["title"]})
        if path == "/repos/alice/app":
            return httpx.Response(
                200, json={"full_name": "alice/app", "html_url": "https://github.com/alice/app"}
            )
        if path == "/repos/alice/app/actions/runs":
            return httpx.Response(404)  # Actions turned off
        if path == "/repos/alice/app/releases":
            return httpx.Response(200, json=[{"tag_name": "v1", "name": "", "html_url": "x"}])
        if path == "/repos/alice/app/issues/7":
            extra = {"state": "open", "user": None, "body": None, "pull_request": {}}
            return httpx.Response(200, json=item | extra | {"created_at": item["updated_at"]})
        if path == "/graphql":
            node = {"number": 3, "title": "Ideas", "url": "x", "updatedAt": item["updated_at"]}
            node |= {"isAnswered": None, "category": {"name": "General"}}
            nodes = {"nodes": [node | {"comments": {"totalCount": 4}}]}
            return httpx.Response(200, json={"data": {"repository": {"discussions": nodes}}})
        if path == "/repos/alice/app/pulls/7/files":
            changed = {"filename": "app.py", "status": "modified", "additions": 1, "deletions": 2}
            changed |= {"patch": "@@ -1,2 +1 @@\n-a\n-b\n+c", "blob_url": "x"}
            return httpx.Response(200, json=[changed])
        if path == "/repos/alice/app/pulls/7/comments":
            note = {"id": 1, "path": "app.py", "line": 1, "side": "RIGHT", "body": "Why?"}
            note |= {"created_at": item["updated_at"], "user": {"login": "bob"}}
            return httpx.Response(200 if req.method == "GET" else 201, json=[note])
        if path == "/repos/alice/app/issues/7/comments":
            return httpx.Response(200 if req.method == "GET" else 201, json=[])
        if path == "/repos/alice/app/pulls/7":
            return httpx.Response(
                200,
                json={
                    "head": {"sha": SHA, "label": "bob:fix"},
                    "base": {
                        "ref": "main",
                        "repo": {"allow_rebase_merge": False, "permissions": {"push": True}},
                    },
                    "merged": False,
                    "mergeable": True,
                    "additions": 1,
                    "deletions": 2,
                    "changed_files": 1,
                },
            )
        if path == "/repos/alice/app/pulls/7/reviews":
            return httpx.Response(200, json=[] if req.method == "GET" else {})
        if path == f"/repos/alice/app/commits/{SHA}/check-runs":
            runs = [{"name": "tests", "status": "completed", "conclusion": "success"}]
            return httpx.Response(200, json={"check_runs": runs})
        if path == "/repos/alice/app/pulls/7/merge":
            return httpx.Response(self.merge_status, json={})
        raise AssertionError(path)

    def discord(self, req, path):
        auth = req.headers["authorization"]
        if path == "/users/@me":
            return httpx.Response(
                200, json={"id": self.discord_id, "username": "alice_dc", "avatar": None}
            )
        if path == "/users/@me/guilds":
            mine = [
                {"id": g, "name": g, "icon": None, "owner": g == OTHER_GUILD, "permissions": "0"}
                for g in (OTHER_GUILD, GUILD)
            ]
            return httpx.Response(200, json=mine if auth.startswith("Bearer") else mine[1:])
        assert auth == "Bot bot-token"
        if path == f"/guilds/{GUILD}":
            roles = [{"id": GUILD, "permissions": str(PERMS)}]
            return httpx.Response(200, json={"id": GUILD, "owner_id": OWNER, "roles": roles})
        if path == f"/guilds/{GUILD}/channels":
            hide = {"id": GUILD, "allow": "0", "deny": str(discord.VIEW_CHANNEL)}
            mute = {"id": GUILD, "allow": "0", "deny": str(discord.SEND_MESSAGES)}
            rows = [(GENERAL, "general", []), (SECRET, "secret", [hide]), (NEWS, "news", [mute])]
            return httpx.Response(
                200,
                json=[
                    {"id": i, "name": n, "type": 0, "position": p, "permission_overwrites": o}
                    for p, (i, n, o) in enumerate(rows)
                ],
            )
        if path == f"/guilds/{GUILD}/threads/active":
            threads = [
                {"id": i, "parent_id": p, "type": 11, "name": "t", "thread_metadata": {}}
                for i, p in ((THREAD, GENERAL), (HIDDEN_THREAD, SECRET))
            ]
            return httpx.Response(200, json={"threads": threads, "members": []})
        if path == f"/guilds/{GUILD}/scheduled-events":
            start = "2027-01-01T00:00:00+00:00"
            return httpx.Response(
                200,
                json=[
                    {"id": "1", "name": n, "channel_id": c, "status": 1}
                    | {"scheduled_start_time": start}
                    for n, c in (("Party", None), ("Secret plan", SECRET))
                ],
            )
        if path.startswith(f"/channels/{GENERAL}/messages/"):
            if req.method == "DELETE":
                return httpx.Response(204)
            return httpx.Response(200, json=self.message(json.loads(req.content)["content"]))
        if path.startswith(f"/guilds/{GUILD}/members/"):
            member = self.members.get(path.rsplit("/", 1)[1])
            return httpx.Response(200, json=member) if member else httpx.Response(404)
        if path == f"/channels/{GENERAL}/messages":
            if req.method == "POST":
                raw = req.content
                if b"payload_json" in raw:  # sent with files
                    raw = raw.split(b'name="payload_json"\r\n\r\n')[1].split(b"\r\n--")[0]
                body = json.loads(raw)
                sent = self.message(body["content"])
                if poll := body.get("poll"):
                    answers = [a | {"answer_id": n} for n, a in enumerate(poll["answers"], 1)]
                    counts = {"answer_counts": [{"id": 1, "count": 3}], "is_finalized": False}
                    sent["poll"] = poll | {"answers": answers, "results": counts}
                return httpx.Response(200, json=sent)
            return httpx.Response(200, json=[self.message(f"hi <@{ALICE}>")])
        raise AssertionError(path)


@pytest.fixture
def fake(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(integrations, "transport", httpx.MockTransport(fake))
    for name, value in {
        "github_client_id": "gh-id",
        "github_client_secret": "gh-secret",
        "discord_client_id": "dc-id",
        "discord_client_secret": "dc-secret",
        "discord_bot_token": "bot-token",
    }.items():
        monkeypatch.setattr(settings, name, value)
    discord.clear_caches()
    return fake


async def start(client, auth, provider) -> str:
    resp = await client.post(f"/api/connections/{provider}/start", headers=h(auth))
    assert resp.status_code == 200, resp.text
    return parse_qs(urlparse(resp.json()["url"]).query)["state"][0]


async def finish(client, provider, state) -> str:
    resp = await client.get(
        f"/api/connections/{provider}/callback", params={"code": "c", "state": state}
    )
    assert resp.status_code == 303
    return resp.headers["location"]


async def connect(client, auth, provider) -> str:
    return await finish(client, provider, await start(client, auth, provider))


async def test_link_list_and_disconnect(client, fake):
    alice = await register(client, "alice")
    assert (await connect(client, alice, "github")).endswith("/?connected=github")
    assert (await connect(client, alice, "discord")).endswith("/?connected=discord")

    listed = (await client.get("/api/connections", headers=h(alice))).json()
    assert [(c["provider"], c["connected"], c["username"]) for c in listed] == [
        ("github", True, "Alice-GH"),
        ("discord", True, "alice_dc"),
    ]
    async with SessionLocal() as session:
        accounts = list(await session.scalars(select(ConnectedAccount)))
    assert not any("token" in a.access_token_enc for a in accounts)  # encrypted at rest

    assert (await client.delete("/api/connections/github", headers=h(alice))).status_code == 204
    assert fake.sent("DELETE", "/applications/gh-id/token")
    assert (await client.get("/api/github/work", headers=h(alice))).status_code == 409


async def test_callback_rejects_forged_or_foreign_state(client, fake):
    alice = await register(client, "alice")
    assert "invalid_state" in await finish(client, "github", "junk")
    state = await start(client, alice, "github")
    assert "invalid_state" in await finish(client, "discord", state)
    client.cookies.clear()  # someone else's browser opens the link
    assert "invalid_state" in await finish(client, "github", state)


async def test_provider_account_links_to_one_user_only(client, fake):
    await connect(client, await register(client, "alice"), "github")
    mallory = await register(client, "mallory")
    assert "already_linked" in await connect(client, mallory, "github")


async def test_unconfigured_provider(client):
    alice = await register(client, "alice")
    resp = await client.post("/api/connections/github/start", headers=h(alice))
    assert resp.status_code == 503


async def test_github_work_issue_and_expired_access(client, fake):
    alice = await register(client, "alice")
    await connect(client, alice, "github")
    work = (await client.get("/api/github/work", headers=h(alice))).json()
    assert work["assigned_issues"][0]["repo"] == "alice/app"
    created = await client.post(
        "/api/github/issues", headers=h(alice), json={"repo": "alice/app", "title": "New"}
    )
    assert created.status_code == 201 and created.json()["title"] == "New"
    bad = await client.post(
        "/api/github/issues", headers=h(alice), json={"repo": "alice/..", "title": "New"}
    )
    assert bad.status_code == 422
    # A revoked GitHub token must not look like an expired DevNex session (401).
    fake.github_status = 401
    assert (await client.get("/api/github/work", headers=h(alice))).status_code == 409


async def test_discord_respects_the_users_own_permissions(client, fake):
    alice = await register(client, "alice")
    await connect(client, alice, "discord")
    guilds = (await client.get("/api/discord/guilds", headers=h(alice))).json()
    assert [(g["id"], g["has_bot"], bool(g["invite_url"])) for g in guilds] == [
        (GUILD, True, False),
        (OTHER_GUILD, False, True),
    ]
    base = f"/api/discord/guilds/{GUILD}/channels"
    channels = (await client.get(base, headers=h(alice))).json()
    assert [(c["name"], c["can_send"]) for c in channels] == [
        ("general", True),
        ("news", False),
        ("t", True),  # the thread in #secret stays hidden
    ]

    # The bot could read #secret; alice can't.
    assert (await client.get(f"{base}/{SECRET}/messages", headers=h(alice))).status_code == 404
    denied = await client.post(f"{base}/{NEWS}/messages", headers=h(alice), json={"content": "hi"})
    assert denied.status_code == 403

    messages = (await client.get(f"{base}/{GENERAL}/messages", headers=h(alice))).json()
    assert messages[0]["content"] == "hi @alice_dc"
    sent = await client.post(
        f"{base}/{GENERAL}/messages", headers=h(alice), json={"content": "@everyone yo"}
    )
    assert sent.status_code == 201
    body = json.loads(fake.sent("POST", f"/api/v10/channels/{GENERAL}/messages")[0].content)
    assert body == {
        "content": r"**alice\_dc**: @everyone yo",
        "allowed_mentions": {"parse": ["users"], "replied_user": True},
    }


async def test_discord_hides_servers_from_non_members(client, fake):
    fake.discord_id = "300000000000000005"
    mallory = await register(client, "mallory")
    await connect(client, mallory, "discord")
    resp = await client.get(f"/api/discord/guilds/{GUILD}/channels", headers=h(mallory))
    assert resp.status_code == 404


async def test_expiring_discord_token_is_refreshed(client, fake):
    alice = await register(client, "alice")
    await connect(client, alice, "discord")
    async with SessionLocal() as session:
        account = await session.scalar(select(ConnectedAccount))
        account.expires_at = utcnow() - timedelta(hours=1)
        await session.commit()
    for _ in range(2):
        assert (await client.get("/api/discord/guilds", headers=h(alice))).status_code == 200
        discord.clear_caches()
    assert fake.refreshes == 1
    used = fake.sent("GET", "/api/v10/users/@me/guilds")
    assert "Bearer dc-token-1" in {r.headers["authorization"] for r in used}


def test_permission_rules():
    guild = {
        "id": "g",
        "owner_id": "o",
        "roles": [
            {"id": "g", "permissions": str(VIEW_SEND_READ)},
            {"id": "admin", "permissions": str(discord.ADMINISTRATOR)},
        ],
    }
    view = str(discord.VIEW_CHANNEL)
    hidden = {"permission_overwrites": [{"id": "g", "allow": "0", "deny": view}]}

    def perms(channel, *roles, user="u", **extra):
        member = {"user": {"id": user}, "roles": list(roles), **extra}
        return discord.compute_permissions(guild, channel, member)

    assert perms(hidden) == 0
    assert perms(hidden, "admin") == discord.ALL
    assert perms(hidden, user="o") == discord.ALL
    invited = {
        "permission_overwrites": [
            *hidden["permission_overwrites"],
            {"id": "team", "allow": view, "deny": "0"},
        ]
    }
    assert perms(invited, "team") == VIEW_SEND_READ
    muted = perms({}, communication_disabled_until="2999-01-01T00:00:00+00:00")
    assert not muted & discord.SEND_MESSAGES and muted & discord.VIEW_CHANNEL
    assert perms({}, communication_disabled_until="2020-01-01T00:00:00+00:00") == VIEW_SEND_READ


async def test_discord_events_polls_and_editing_own_messages(client, fake):
    alice = await register(client, "alice")
    await connect(client, alice, "discord")
    base = f"/api/discord/guilds/{GUILD}"
    events = (await client.get(f"{base}/events", headers=h(alice))).json()
    assert [e["name"] for e in events] == ["Party"]  # the other is in a channel she can't see

    poll = await client.post(
        f"{base}/channels/{GENERAL}/polls",
        headers=h(alice),
        json={"question": "Ship it?", "answers": ["Yes", "No"]},
    )
    assert poll.status_code == 201
    assert [a["votes"] for a in poll.json()["poll"]["answers"]] == [3, 0]

    message = f"{base}/channels/{GENERAL}/messages/400000000000000001"
    edited = await client.patch(message, headers=h(alice), json={"content": "fixed"})
    assert edited.json()["my_text"] == "fixed"
    listed = (await client.get(message.rsplit("/", 1)[0], headers=h(alice))).json()
    assert listed[0]["my_text"] is not None and listed[0]["reactions"][0]["count"] == 2

    # Same server, same permissions, but bob didn't send it.
    fake.discord_id = "300000000000000002"
    fake.members[fake.discord_id] = {"user": {"id": fake.discord_id}, "roles": []}
    bob = await register(client, "bob")
    await connect(client, bob, "discord")
    listed = (await client.get(message.rsplit("/", 1)[0], headers=h(bob))).json()
    assert listed[0]["my_text"] is None
    assert (await client.delete(message, headers=h(bob))).status_code == 404
    assert (await client.delete(message, headers=h(alice))).status_code == 204

    files = message.replace("/messages/400000000000000001", "/files")
    upload = {"files": ("../notes.txt", b"hello")}
    assert (await client.post(files, headers=h(alice), files=upload)).status_code == 201
    body = fake.sent("POST", f"/api/v10/channels/{GENERAL}/messages")[-1].content
    assert b'name="files[0]"; filename=".._notes.txt"' in body and b"hello" in body
    no_files = await client.post(files.replace(GENERAL, NEWS), headers=h(alice), files=upload)
    assert no_files.status_code == 403


async def test_live_event_drops_the_cached_messages(client, fake):
    alice = await register(client, "alice")
    await connect(client, alice, "discord")
    url = f"/api/discord/guilds/{GUILD}/channels/{GENERAL}/messages"
    for _ in range(2):
        await client.get(url, headers=h(alice))
    path = f"/api/v10/channels/{GENERAL}/messages"
    assert len(fake.sent("GET", path)) == 1
    await handle_event("MESSAGE_CREATE", {"guild_id": GUILD, "channel_id": GENERAL})
    await client.get(url, headers=h(alice))
    assert len(fake.sent("GET", path)) == 2


async def test_github_pull_request_review_and_merge(client, fake):
    alice = await register(client, "alice")
    await connect(client, alice, "github")
    overview = await client.get("/api/github/repos/alice/app", headers=h(alice))
    assert overview.status_code == 200, overview.text
    assert overview.json()["runs"] == [] and overview.json()["releases"][0]["name"] == "v1"

    item = "/api/github/repos/alice/app/items/7"
    detail = (await client.get(item, headers=h(alice))).json()
    assert detail["author"] == "ghost"
    assert detail["pull"]["checks"][0]["state"] == "success"
    assert detail["pull"]["merge_methods"] == ["squash", "merge"]

    assert overview.json()["discussions"][0]["comments"] == 4
    changes = (await client.get(f"{item}/files", headers=h(alice))).json()
    assert changes["files"][0]["patch"].endswith("+c")
    assert changes["comments"][0]["author"] == "bob"

    async def post(action, **body):
        return (await client.post(f"{item}/{action}", headers=h(alice), json=body)).status_code

    assert await post("reviews", event="REQUEST_CHANGES", sha=SHA) == 422  # needs a comment
    assert await post("reviews", event="APPROVE", sha=SHA) == 204
    assert await post("comments", body="Nice") == 204
    line = {"path": "app.py", "line": 1, "side": "RIGHT"}
    assert await post("line-comments", **line, body="Hm", sha=SHA) == 204
    assert await post("merge", method="squash", sha=SHA) == 204
    sent = json.loads(fake.sent("PUT", "/repos/alice/app/pulls/7/merge")[0].content)
    assert sent == {"merge_method": "squash", "sha": SHA}
    fake.merge_status = 409  # someone pushed meanwhile; must not read as "reconnect GitHub"
    assert await post("merge", method="squash", sha=SHA) == 422
