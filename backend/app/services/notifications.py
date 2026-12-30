import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Channel,
    ChannelKind,
    Community,
    Issue,
    Membership,
    Message,
    Notification,
    Repository,
    User,
)
from app.realtime.hub import hub
from app.schemas.social import NotificationOut
from app.services.blocks import blocked_with

MENTION = re.compile(r"(?<![\w@./])@([A-Za-z0-9_]{3,32})\b")
MAX_MENTIONS = 20


def record(
    session: AsyncSession, user_id: uuid.UUID, actor: User, kind: str, **data: str
) -> Notification:
    """Add to the session. Call `publish` after commit."""
    item = Notification(user_id=user_id, actor_id=actor.id, kind=kind, data=data)
    item.actor = actor
    session.add(item)
    return item


async def publish(items: list[Notification]) -> None:
    for item in items:
        out = NotificationOut.model_validate(item).model_dump(mode="json")
        await hub.publish(f"user:{item.user_id}", "notification.created", out)


async def for_message(
    session: AsyncSession, message: Message, channel: Channel, author: User
) -> list[Notification]:
    """Notify the people a community message is about: once each, and only members."""
    community = await session.get(Community, channel.community_id)
    assert community is not None
    where, link = f"#{channel.name}", f"/c/{community.slug}/ch/{channel.id}"
    kinds: dict[uuid.UUID, str] = {}

    if channel.kind == ChannelKind.THREAD:
        row = (
            await session.execute(
                select(Issue.number, Issue.title, Issue.author_id, Repository.name)
                .join(Repository, Repository.id == Issue.repository_id)
                .where(Issue.channel_id == channel.id)
            )
        ).first()
        if row:
            number, title, issue_author, repo = row
            where = f"{repo} #{number}: {title}"
            link = f"/c/{community.slug}/repos/{repo}/issues/{number}"
            kinds[issue_author] = "issue"
    names = {n.lower() for n in MENTION.findall(message.content)}
    if names:
        found = select(User.id).where(User.username.in_(sorted(names)[:MAX_MENTIONS]))
        kinds.update(dict.fromkeys(await session.scalars(found), "mention"))
    if message.reply_to_id:
        parent = await session.get(Message, message.reply_to_id)
        if parent is not None:
            kinds[parent.author_id] = "reply"

    kinds.pop(author.id, None)
    if not kinds:
        return []
    members = set(
        await session.scalars(
            select(Membership.user_id).where(
                Membership.community_id == community.id, Membership.user_id.in_(list(kinds))
            )
        )
    )
    members -= await blocked_with(session, author.id, list(members))
    excerpt = message.content[:200] or "Sent a file"
    return [
        record(session, uid, author, kind, where=where, link=link, excerpt=excerpt)
        for uid, kind in kinds.items()
        if uid in members
    ]
