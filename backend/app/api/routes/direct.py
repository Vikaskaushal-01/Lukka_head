"""Direct messages. Sending, editing and history go through the normal message routes."""

import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, SessionDep, not_found
from app.api.routes.users import get_by_username
from app.core import ratelimit
from app.models import Channel, ChannelKind, DirectChannel, Message, User
from app.schemas.message import MessageOut
from app.schemas.social import DirectOut, DirectStart
from app.schemas.user import UserPublic
from app.services.blocks import blocked_with

router = APIRouter(prefix="/direct", tags=["direct messages"])


async def _find(session: AsyncSession, a: uuid.UUID, b: uuid.UUID) -> DirectChannel | None:
    return await session.scalar(
        select(DirectChannel).where(DirectChannel.user_a_id == a, DirectChannel.user_b_id == b)
    )


@router.post("", response_model=DirectOut, summary="Open a conversation with someone")
async def start(body: DirectStart, session: SessionDep, user: CurrentUser) -> DirectOut:
    other = await get_by_username(session, body.username)
    if other.id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can't message yourself")
    a, b = sorted((user.id, other.id))
    direct = await _find(session, a, b)
    blocked = bool(await blocked_with(session, user.id, [other.id]))
    if direct is None:
        if blocked:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You can't message this person")
        await ratelimit.hit(f"direct:{user.id}", 20, 3600)  # slows down spam to strangers
        channel = Channel(community_id=None, name="direct", kind=ChannelKind.DIRECT)
        session.add(channel)
        await session.flush()
        direct = DirectChannel(channel_id=channel.id, user_a_id=a, user_b_id=b)
        session.add(direct)
        try:
            await session.commit()
        except IntegrityError:  # both opened it at the same moment
            await session.rollback()
            direct = await _find(session, a, b)
            assert direct is not None
    return DirectOut(
        channel_id=direct.channel_id,
        user=UserPublic.model_validate(other),
        last_message=None,
        can_write=not blocked and not other.is_deleted,
    )


@router.get("", response_model=list[DirectOut])
async def conversations(session: SessionDep, user: CurrentUser) -> list[DirectOut]:
    """Latest first. Conversations nobody has written in yet are left out."""
    latest = (
        select(Message.channel_id, func.max(Message.created_at).label("at"))
        .join(DirectChannel, DirectChannel.channel_id == Message.channel_id)
        .where(or_(DirectChannel.user_a_id == user.id, DirectChannel.user_b_id == user.id))
        .group_by(Message.channel_id)
        .subquery()
    )
    rows = (
        await session.execute(
            select(DirectChannel, Message)
            .join(latest, latest.c.channel_id == DirectChannel.channel_id)
            .join(
                Message,
                (Message.channel_id == latest.c.channel_id) & (Message.created_at == latest.c.at),
            )
            .order_by(latest.c.at.desc())
            .limit(100)
        )
    ).all()
    ids = [d.other(user.id) for d, _ in rows]
    people = {u.id: u for u in await session.scalars(select(User).where(User.id.in_(ids)))}
    blocked = await blocked_with(session, user.id, ids)
    out = {
        d.channel_id: DirectOut(
            channel_id=d.channel_id,
            user=UserPublic.model_validate(people[d.other(user.id)]),
            last_message=MessageOut.model_validate(m),
            can_write=d.other(user.id) not in blocked and not people[d.other(user.id)].is_deleted,
        )
        for d, m in rows
    }
    return list(out.values())


@router.get("/{channel_id}", response_model=DirectOut)
async def conversation(channel_id: uuid.UUID, session: SessionDep, user: CurrentUser) -> DirectOut:
    direct = await session.get(DirectChannel, channel_id)
    if direct is None or user.id not in (direct.user_a_id, direct.user_b_id):
        raise not_found("Conversation")
    other = await session.get(User, direct.other(user.id))
    assert other is not None
    blocked = await blocked_with(session, user.id, [other.id])
    return DirectOut(
        channel_id=channel_id,
        user=UserPublic.model_validate(other),
        last_message=None,
        can_write=not blocked and not other.is_deleted,
    )
