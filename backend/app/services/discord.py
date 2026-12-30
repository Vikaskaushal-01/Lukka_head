"""Discord access.

A user's own token can only identify them and list their servers. Discord allows only bots
to read and send channel messages, so those calls use the DevNex bot. The bot often sees more
than the user does, so every call first works out the *user's* permissions in the channel.
"""

import asyncio
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from weakref import WeakValueDictionary

import httpx

from app.core.config import settings
from app.models import ConnectedAccount, Provider
from app.services.integrations import IntegrationError, TTLCache, request
from app.services.oauth import reconnect_error

API = "https://discord.com/api/v10"

ADMINISTRATOR = 1 << 3
MANAGE_GUILD = 1 << 5
VIEW_CHANNEL = 1 << 10
SEND_MESSAGES = 1 << 11
ATTACH_FILES = 1 << 15
READ_HISTORY = 1 << 16
SEND_IN_THREADS = 1 << 38
SEND_POLLS = 1 << 49
ALL = ~0
READ = VIEW_CHANNEL | READ_HISTORY
BOT_PERMISSIONS = READ | SEND_MESSAGES | SEND_IN_THREADS | SEND_POLLS | ATTACH_FILES
SNOWFLAKE = re.compile(r"[0-9]{15,20}")

TEXT_CHANNEL_TYPES = {0, 5}  # text, announcement
# Public threads and forum posts. Private threads (12) have their own member list; leave them out.
THREAD_TYPES = {10, 11}
MAX_LENGTH = 2000  # Discord's limit, including the author prefix we add

_user_guilds = TTLCache(60)
_bot_guilds = TTLCache(30)
_guild_state = TTLCache(30)
_messages = TTLCache(3)  # many dashboards may poll the same channel
_events = TTLCache(60)
_caches = (_user_guilds, _bot_guilds, _guild_state, _messages, _events)
_loading: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
_outdated: set[str] = set()  # changed while being fetched, so the result must not be cached


def clear_caches() -> None:
    for cache in _caches:
        cache.clear()


def forget_user(account: ConnectedAccount) -> None:
    _user_guilds.pop(account.provider_user_id)


def forget_messages(channel_id: str) -> None:
    _messages.pop(channel_id)
    if channel_id in _loading:
        _outdated.add(channel_id)


def forget_guild(guild_id: str) -> None:
    _guild_state.pop(guild_id)
    _events.pop(guild_id)
    _bot_guilds.clear()


async def _call(auth: str, method: str, path: str, **kwargs: Any) -> httpx.Response:
    resp = await request(
        "Discord",
        method,
        f"{API}{path}",
        headers={
            "Authorization": auth,
            "User-Agent": f"DiscordBot ({settings.public_url}, 0.1)",
        },
        **kwargs,
    )
    if resp.status_code == 429:
        raise IntegrationError("Discord rate limit reached, try again shortly", 429)
    if resp.status_code >= 500:
        raise IntegrationError("Discord is unavailable, try again shortly")
    return resp


async def _bot(method: str, path: str, **kwargs: Any) -> Any:
    if not settings.discord_bot_token:
        raise IntegrationError("The Discord bot is not set up on this server yet", 503)
    resp = await _call(f"Bot {settings.discord_bot_token}", method, path, **kwargs)
    if resp.status_code == 401:
        raise IntegrationError("The Discord bot token is invalid", 503)
    if resp.status_code == 403:
        raise IntegrationError("The DevNex bot doesn't have access to that in Discord", 403)
    if resp.status_code == 404:
        raise IntegrationError("Not found on Discord", 404)
    if resp.status_code >= 400:
        raise IntegrationError(f"Discord rejected the request ({resp.status_code})", 422)
    return resp.json() if resp.status_code != 204 else None


# ------------------------------------------------------------------------ servers


async def _bot_guild_ids() -> set[str]:
    if not settings.discord_bot_token:
        return set()
    cached = _bot_guilds.get("ids")
    if cached is not None:
        return cached
    ids: list[str] = []
    after = "0"
    while True:
        page = await _bot("GET", "/users/@me/guilds", params={"limit": 200, "after": after})
        ids += [g["id"] for g in page]
        if len(page) < 200:
            break
        after = page[-1]["id"]
    _bot_guilds.set("ids", set(ids))
    return set(ids)


def _invite_url(guild_id: str) -> str:
    return (
        f"https://discord.com/oauth2/authorize?client_id={settings.discord_client_id}"
        f"&scope=bot&permissions={BOT_PERMISSIONS}&guild_id={guild_id}&disable_guild_select=true"
    )


async def list_guilds(account: ConnectedAccount, token: str) -> list[dict]:
    guilds = _user_guilds.get(account.provider_user_id)
    if guilds is None:
        resp = await _call(f"Bearer {token}", "GET", "/users/@me/guilds")
        if resp.status_code == 401:
            raise reconnect_error(Provider.DISCORD)
        if resp.status_code != 200:
            raise IntegrationError(f"Discord returned {resp.status_code}")
        guilds = resp.json()
        _user_guilds.set(account.provider_user_id, guilds)

    with_bot = await _bot_guild_ids()
    out = []
    for g in guilds:
        can_manage = g.get("owner") or int(g["permissions"]) & (ADMINISTRATOR | MANAGE_GUILD)
        has_bot = g["id"] in with_bot
        can_invite = bool(settings.discord_bot_token and can_manage and not has_bot)
        out.append(
            {
                "id": g["id"],
                "name": g["name"],
                "icon_url": f"https://cdn.discordapp.com/icons/{g['id']}/{g['icon']}.png?size=64"
                if g.get("icon")
                else None,
                "has_bot": has_bot,
                "invite_url": _invite_url(g["id"]) if can_invite else None,
            }
        )
    return sorted(out, key=lambda g: (not g["has_bot"], g["name"].lower()))


# -------------------------------------------------------------------- permissions


def _timed_out(member: dict) -> bool:
    until = member.get("communication_disabled_until")  # stays set, in the past, once it ends
    return bool(until) and datetime.fromisoformat(until) > datetime.now(UTC)


def compute_permissions(guild: dict, channel: dict, member: dict) -> int:
    """https://docs.discord.com/developers/topics/permissions#permission-overwrites"""
    user_id = member["user"]["id"]
    if guild["owner_id"] == user_id:
        return ALL
    role_ids = set(member["roles"])
    perms = 0
    for role in guild["roles"]:
        if role["id"] == guild["id"] or role["id"] in role_ids:  # @everyone shares the guild id
            perms |= int(role["permissions"])
    if perms & ADMINISTRATOR:
        return ALL

    overwrites = {o["id"]: o for o in channel.get("permission_overwrites", [])}
    if everyone := overwrites.get(guild["id"]):
        perms = perms & ~int(everyone["deny"]) | int(everyone["allow"])
    allow = deny = 0
    for role_id in role_ids:
        if o := overwrites.get(role_id):
            allow |= int(o["allow"])
            deny |= int(o["deny"])
    perms = perms & ~deny | allow
    if o := overwrites.get(user_id):
        perms = perms & ~int(o["deny"]) | int(o["allow"])

    # Timed out, or hasn't passed the server's membership screening: read only.
    if _timed_out(member) or member.get("pending"):
        perms &= READ
    return perms if perms & VIEW_CHANNEL else 0


@dataclass
class GuildView:
    """A server as one particular user is allowed to see it."""

    guild: dict
    channels: list[dict]
    member: dict

    def find(self, channel_id: str) -> dict | None:
        return next((c for c in self.channels if c["id"] == channel_id), None)

    def permissions(self, channel: dict) -> int:
        """SEND_MESSAGES in the result means "may send here", in threads too."""
        if channel["type"] not in THREAD_TYPES:
            return compute_permissions(self.guild, channel, self.member)
        parent = self.find(channel["parent_id"])
        if parent is None:
            return 0
        perms = compute_permissions(self.guild, parent, self.member)
        # Threads inherit everything but sending, which has its own permission.
        can_send = perms & SEND_IN_THREADS and not channel["thread_metadata"].get("locked")
        return perms | SEND_MESSAGES if can_send else perms & ~SEND_MESSAGES


async def _guild_view(account: ConnectedAccount, guild_id: str) -> GuildView:
    state = _guild_state.get(guild_id)
    if state is None:
        guild, channels, active = await asyncio.gather(
            _bot("GET", f"/guilds/{guild_id}"),
            _bot("GET", f"/guilds/{guild_id}/channels"),
            _bot("GET", f"/guilds/{guild_id}/threads/active"),
        )
        state = guild, channels + active["threads"]
        _guild_state.set(guild_id, state)
    key = (guild_id, account.provider_user_id)
    member = _guild_state.get(key)
    if member is None:
        # 404s for non-members, so this is also the membership check.
        member = await _bot("GET", f"/guilds/{guild_id}/members/{account.provider_user_id}")
        _guild_state.set(key, member)
    return GuildView(*state, member)


async def list_channels(account: ConnectedAccount, guild_id: str) -> list[dict]:
    """Channels in Discord's order, then active threads and forum posts, newest first."""
    view = await _guild_view(account, guild_id)
    category_position = {c["id"]: c["position"] for c in view.channels if c["type"] == 4}
    names = {c["id"]: c["name"] for c in view.channels}

    def visible(types: set[int]) -> list[dict]:
        return [
            c for c in view.channels if c["type"] in types and view.permissions(c) & VIEW_CHANNEL
        ]

    channels = visible(TEXT_CHANNEL_TYPES)
    channels.sort(key=lambda c: (category_position.get(c.get("parent_id"), -1), c["position"]))
    threads = sorted(visible(THREAD_TYPES), key=lambda c: int(c["id"]), reverse=True)
    out = []
    for c in channels + threads:
        perms = view.permissions(c)
        is_thread = c["type"] in THREAD_TYPES
        out.append(
            {
                "id": c["id"],
                "name": c["name"],
                "topic": c.get("topic") or "",
                "kind": "thread" if is_thread else "channel",
                "parent": names.get(c["parent_id"]) if is_thread else None,
                "can_send": bool(perms & SEND_MESSAGES),
                "can_attach": bool(perms & SEND_MESSAGES and perms & ATTACH_FILES),
                "can_poll": bool(perms & SEND_MESSAGES and perms & SEND_POLLS),
            }
        )
    return out


async def authorize(account: ConnectedAccount, guild_id: str, channel_id: str, needed: int) -> None:
    """Raise unless the user themselves has these permissions in the channel."""
    view = await _guild_view(account, guild_id)
    channel = view.find(channel_id)
    if channel is None or channel["type"] not in TEXT_CHANNEL_TYPES | THREAD_TYPES:
        raise IntegrationError("Channel not found", 404)
    perms = view.permissions(channel)
    if not perms & VIEW_CHANNEL:
        raise IntegrationError("Channel not found", 404)
    if perms & needed != needed:
        raise IntegrationError("Discord doesn't allow you to do that in this channel", 403)


async def list_events(account: ConnectedAccount, guild_id: str) -> list[dict]:
    view = await _guild_view(account, guild_id)
    events = _events.get(guild_id)
    if events is None:
        events = await _bot(
            "GET", f"/guilds/{guild_id}/scheduled-events", params={"with_user_count": "true"}
        )
        _events.set(guild_id, events)
    out = []
    for e in sorted(events, key=lambda e: e["scheduled_start_time"]):
        location = (e.get("entity_metadata") or {}).get("location")
        if e.get("channel_id"):  # held in a voice or stage channel, which may be hidden
            channel = view.find(e["channel_id"])
            if channel is None or not view.permissions(channel) & VIEW_CHANNEL:
                continue
            location = channel["name"]
        out.append(
            {
                "id": e["id"],
                "name": e["name"],
                "description": e.get("description") or "",
                "location": location,
                "starts_at": e["scheduled_start_time"],
                "is_live": e["status"] == 2,
                "interested": e.get("user_count") or 0,
                "url": f"https://discord.com/events/{guild_id}/{e['id']}",
            }
        )
    return out


# ----------------------------------------------------------------------- messages


def _name(user: dict) -> str:
    return user.get("global_name") or user["username"]


def _text(m: dict) -> str:
    content = m.get("content") or ""
    for u in m.get("mentions", []):
        content = re.sub(rf"<@!?{u['id']}>", lambda _, n=_name(u): f"@{n}", content)
    return re.sub(r"<a?(:\w+:)\d+>", r"\1", content)  # custom emoji


def _poll(p: dict) -> dict:
    results = p.get("results") or {}
    votes = {c["id"]: c["count"] for c in results.get("answer_counts", [])}
    return {
        "question": p["question"].get("text") or "",
        "answers": [
            {"text": a["poll_media"].get("text") or "", "votes": votes.get(a["answer_id"], 0)}
            for a in p["answers"]
        ],
        "multiselect": p.get("allow_multiselect", False),
        "ends_at": p.get("expiry"),
        "is_final": results.get("is_finalized", False),
    }


def _message(guild_id: str, m: dict) -> dict:
    author = m["author"]
    content = _text(m)
    for e in m.get("embeds", []):  # how other bots post, e.g. GitHub webhooks
        # Link previews repeat what the message already links to.
        if e.get("type", "rich") == "rich":
            parts = [e.get("title"), e.get("description"), e.get("url")]
            content = "\n".join(filter(None, [content, *parts]))
    avatar = author.get("avatar")
    replied = m.get("referenced_message")
    return {
        "id": m["id"],
        "author": _name(author),
        "avatar_url": f"https://cdn.discordapp.com/avatars/{author['id']}/{avatar}.png?size=64"
        if avatar
        else None,
        "is_bot": author.get("bot", False),
        "content": content,
        "attachments": [
            {
                "name": a["filename"],
                "url": a["url"],
                "is_image": (a.get("content_type") or "").startswith("image/"),
            }
            for a in m.get("attachments", [])
        ],
        "reactions": [
            {
                "name": r["emoji"].get("name") or "emoji",
                "image_url": f"https://cdn.discordapp.com/emojis/{r['emoji']['id']}.webp?size=32"
                if r["emoji"].get("id")
                else None,
                "count": r["count"],
            }
            for r in m.get("reactions", [])
        ],
        "reply_to": {"author": _name(replied["author"]), "content": _text(replied)[:200]}
        if replied
        else None,
        "poll": _poll(m["poll"]) if m.get("poll") else None,
        "edited": bool(m.get("edited_timestamp")),
        "created_at": m["timestamp"],
        "url": f"https://discord.com/channels/{guild_id}/{m['channel_id']}/{m['id']}",
        "raw": m.get("content") or "",
    }


async def _fetch(guild_id: str, channel_id: str, **params: Any) -> list[dict]:
    raw = await _bot("GET", f"/channels/{channel_id}/messages", params={"limit": 50, **params})
    return [_message(guild_id, m) for m in reversed(raw)]


async def list_messages(
    account: ConnectedAccount, guild_id: str, channel_id: str, before: str | None = None
) -> list[dict]:
    """The latest 50 messages, or the 50 before a given one. Oldest first."""
    await authorize(account, guild_id, channel_id, READ)
    if before:
        return await _fetch(guild_id, channel_id, before=before)
    # When a message arrives every open dashboard asks at once; make one call for all of them.
    async with _loading.setdefault(channel_id, asyncio.Lock()):
        messages = _messages.get(channel_id)
        if messages is None:
            _outdated.discard(channel_id)
            messages = await _fetch(guild_id, channel_id)
            if channel_id not in _outdated:
                _messages.set(channel_id, messages)
    return messages


def _prefix(account: ConnectedAccount) -> str:
    # The bot is the sender, so say who is speaking. The name comes from the verified account.
    name = re.sub(r"([*_~`|])", r"\\\1", account.username)
    return f"**{name}**"


def own_text(raw: str) -> str:
    """A message sent through DevNex, without the name we put in front."""
    return re.sub(r"^\*\*.+?\*\*: ", "", raw, count=1)


def _body(account: ConnectedAccount, content: str) -> dict:
    text = f"{_prefix(account)}: {content}"
    if len(text) > MAX_LENGTH:
        raise IntegrationError("Message is too long for Discord", 422)
    # Never let the bot's permissions turn a user's text into an @everyone or role ping.
    return {"content": text, "allowed_mentions": {"parse": ["users"], "replied_user": True}}


async def _post(
    guild_id: str, channel_id: str, body: dict, files: list[tuple[str, bytes]] | None = None
) -> dict:
    payload: dict[str, Any] = {"json": body}
    if files:
        payload = {
            "data": {"payload_json": json.dumps(body)},
            "files": {f"files[{i}]": f for i, f in enumerate(files)},
            "timeout": 60,
        }
    sent = await _bot("POST", f"/channels/{channel_id}/messages", **payload)
    forget_messages(channel_id)
    return _message(guild_id, sent)


async def send_message(
    account: ConnectedAccount,
    guild_id: str,
    channel_id: str,
    content: str,
    reply_to: str | None = None,
    files: list[tuple[str, bytes]] | None = None,
) -> dict:
    needed = VIEW_CHANNEL | SEND_MESSAGES | (ATTACH_FILES if files else 0)
    await authorize(account, guild_id, channel_id, needed)
    body = _body(account, content)
    if reply_to:
        body["message_reference"] = {"message_id": reply_to, "fail_if_not_exists": False}
    return await _post(guild_id, channel_id, body, files)


async def create_poll(
    account: ConnectedAccount,
    guild_id: str,
    channel_id: str,
    question: str,
    answers: list[str],
    hours: int,
    multiselect: bool,
) -> dict:
    await authorize(account, guild_id, channel_id, VIEW_CHANNEL | SEND_MESSAGES | SEND_POLLS)
    body = {
        "content": f"{_prefix(account)} started a poll",
        "allowed_mentions": {"parse": []},
        "poll": {
            "question": {"text": question},
            "answers": [{"poll_media": {"text": a}} for a in answers],
            "duration": hours,
            "allow_multiselect": multiselect,
        },
    }
    return await _post(guild_id, channel_id, body)


async def edit_message(
    account: ConnectedAccount, guild_id: str, channel_id: str, message_id: str, content: str
) -> dict:
    """The caller has checked that this user sent the message."""
    await authorize(account, guild_id, channel_id, VIEW_CHANNEL | SEND_MESSAGES)
    edited = await _bot(
        "PATCH", f"/channels/{channel_id}/messages/{message_id}", json=_body(account, content)
    )
    forget_messages(channel_id)
    return _message(guild_id, edited)


async def delete_message(
    account: ConnectedAccount, guild_id: str, channel_id: str, message_id: str
) -> None:
    """The caller has checked that this user sent the message."""
    await authorize(account, guild_id, channel_id, VIEW_CHANNEL)
    await _bot("DELETE", f"/channels/{channel_id}/messages/{message_id}")
    forget_messages(channel_id)
