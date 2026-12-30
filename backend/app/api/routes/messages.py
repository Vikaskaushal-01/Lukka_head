import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.api.deps import (
    CurrentUser,
    SessionDep,
    channel_with_access,
    forbidden,
    not_found,
)
from app.core import ratelimit
from app.models import (
    ROLE_RANK,
    Channel,
    ChannelKind,
    DirectChannel,
    MemberRole,
    Message,
    Upload,
    User,
)
from app.models.base import utcnow
from app.realtime.hub import hub
from app.schemas.message import MessageCreate, MessageOut, MessageUpdate
from app.services import notifications

router = APIRouter(tags=["messages"])


def _topic(channel_id: uuid.UUID) -> str:
    return f"channel:{channel_id}"


@router.get("/channels/{channel_id}/messages", response_model=list[MessageOut])
async def list_messages(
    channel_id: uuid.UUID,
    session: SessionDep,
    user: CurrentUser,
    before: uuid.UUID | None = Query(default=None, description="Message id to page back from"),
    limit: int = Query(default=50, ge=1, le=100),
) -> list[Message]:
    """Newest first. Pass the oldest id you have as `before` to load history."""
    await channel_with_access(session, channel_id, user)
    stmt = select(Message).where(Message.channel_id == channel_id)
    if before is not None:
        anchor = await session.get(Message, before)
        if anchor is None or anchor.channel_id != channel_id:
            raise not_found("Message")
        stmt = stmt.where(Message.created_at < anchor.created_at)
    stmt = stmt.order_by(Message.created_at.desc()).limit(limit)
    return list(await session.scalars(stmt))


@router.post(
    "/channels/{channel_id}/messages",
    response_model=MessageOut,
    status_code=status.HTTP_201_CREATED,
)
async def send_message(
    channel_id: uuid.UUID, body: MessageCreate, session: SessionDep, user: CurrentUser
) -> Message:
    await ratelimit.hit(f"message:{user.id}", 60, 60)
    channel, _ = await channel_with_access(session, channel_id, user, write=True)
    content = body.content.strip()
    if body.reply_to_id is not None:
        parent = await session.get(Message, body.reply_to_id)
        if parent is None or parent.channel_id != channel_id:
            raise not_found("Replied message")
    message = Message(
        channel_id=channel_id, author_id=user.id, content=content, reply_to_id=body.reply_to_id
    )
    message.author = user
    message.attachments = await _take_uploads(session, user, body.upload_ids)
    session.add(message)
    await session.flush()
    items = []
    if channel.kind != ChannelKind.DIRECT:
        items = await notifications.for_message(session, message, channel, user)
    await session.commit()
    out = MessageOut.model_validate(message)
    await hub.publish(_topic(channel_id), "message.created", out.model_dump(mode="json"))
    await notifications.publish(items)
    await _announce(session, channel, user)
    return message


async def _take_uploads(session: SessionDep, user: User, ids: list[uuid.UUID]) -> list[Upload]:
    if not ids:
        return []
    found = list(
        await session.scalars(
            select(Upload).where(
                Upload.id.in_(ids), Upload.owner_id == user.id, Upload.message_id.is_(None)
            )
        )
    )
    if len(found) != len(set(ids)):
        raise not_found("File")
    return found


async def _announce(session: SessionDep, channel: Channel, author: User) -> None:
    """Tell people who don't have the channel open that there is something new in it."""
    data = {"channel_id": str(channel.id), "author_id": str(author.id)}
    if channel.kind == ChannelKind.DIRECT:
        direct = await session.get(DirectChannel, channel.id)
        name = {"author_name": author.display_name}
        for user_id in (direct.user_a_id, direct.user_b_id):
            await hub.publish(f"user:{user_id}", "direct.message", data | name)
    elif channel.kind != ChannelKind.THREAD:
        await hub.publish(f"community:{channel.community_id}", "message.activity", data)


async def _own_or_moderate(
    session: SessionDep, message_id: uuid.UUID, user, *, allow_moderator: bool
) -> Message:
    message = await session.get(Message, message_id)
    if message is None:
        raise not_found("Message")
    _, membership = await channel_with_access(session, message.channel_id, user)
    if message.author_id == user.id:
        return message
    if (
        membership
        and allow_moderator
        and ROLE_RANK[membership.role] >= ROLE_RANK[MemberRole.MODERATOR]
    ):
        return message
    raise forbidden()


@router.patch("/messages/{message_id}", response_model=MessageOut)
async def edit_message(
    message_id: uuid.UUID, body: MessageUpdate, session: SessionDep, user: CurrentUser
) -> Message:
    message = await _own_or_moderate(session, message_id, user, allow_moderator=False)
    content = body.content.strip()
    if not content and not message.attachments:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Message is empty")
    message.content = content
    message.edited_at = utcnow()
    await session.commit()
    out = MessageOut.model_validate(message)
    await hub.publish(_topic(message.channel_id), "message.updated", out.model_dump(mode="json"))
    return message


@router.delete("/messages/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_message(message_id: uuid.UUID, session: SessionDep, user: CurrentUser) -> None:
    message = await _own_or_moderate(session, message_id, user, allow_moderator=True)
    channel_id = message.channel_id
    await session.delete(message)
    await session.commit()
    await hub.publish(_topic(channel_id), "message.deleted", {"id": str(message_id)})
