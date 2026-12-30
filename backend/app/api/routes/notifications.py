import uuid

from fastapi import APIRouter, Query, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, SessionDep, channel_with_access
from app.models import (
    Channel,
    ChannelKind,
    ChannelRead,
    DirectChannel,
    Membership,
    Message,
    Notification,
)
from app.models.base import utcnow
from app.realtime.hub import hub
from app.schemas.social import NotificationOut, UnreadOut

router = APIRouter(tags=["notifications"])


@router.get("/notifications", response_model=list[NotificationOut])
async def notifications(
    session: SessionDep, user: CurrentUser, limit: int = Query(default=50, ge=1, le=100)
) -> list[Notification]:
    return list(
        await session.scalars(
            select(Notification)
            .where(Notification.user_id == user.id)
            .order_by(Notification.created_at.desc())
            .limit(limit)
        )
    )


@router.post("/notifications/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_notifications_read(session: SessionDep, user: CurrentUser) -> None:
    await session.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    await session.commit()
    await hub.publish(f"user:{user.id}", "unread.changed", None)


@router.get("/unread", response_model=UnreadOut)
async def unread(session: SessionDep, user: CurrentUser) -> UnreadOut:
    def newer_than(baseline):
        """Someone else wrote after I last read (or after I joined, if I never opened it)."""
        return (
            select(Message.id)
            .where(
                Message.channel_id == Channel.id,
                Message.author_id != user.id,
                Message.created_at > func.coalesce(ChannelRead.last_read_at, baseline),
            )
            .exists()
        )

    read = (ChannelRead.channel_id == Channel.id) & (ChannelRead.user_id == user.id)
    in_communities = (
        await session.execute(
            select(Channel.id, Channel.community_id)
            .join(Membership, Membership.community_id == Channel.community_id)
            .outerjoin(ChannelRead, read)
            .where(
                Membership.user_id == user.id,
                Channel.kind.in_([ChannelKind.TEXT, ChannelKind.ANNOUNCEMENT]),
                newer_than(Membership.joined_at),
            )
        )
    ).all()
    direct = await session.scalars(
        select(Channel.id)
        .join(DirectChannel, DirectChannel.channel_id == Channel.id)
        .outerjoin(ChannelRead, read)
        .where(
            or_(DirectChannel.user_a_id == user.id, DirectChannel.user_b_id == user.id),
            newer_than(Channel.created_at),
        )
    )
    count = await session.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
    )
    return UnreadOut(
        channels=[c for c, _ in in_communities],
        communities=list({community for _, community in in_communities}),
        direct=list(direct),
        notifications=count or 0,
    )


@router.post("/channels/{channel_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_read(channel_id: uuid.UUID, session: SessionDep, user: CurrentUser) -> None:
    await channel_with_access(session, channel_id, user)
    user_id = user.id
    await session.merge(ChannelRead(user_id=user_id, channel_id=channel_id, last_read_at=utcnow()))
    try:
        await session.commit()
    except IntegrityError:  # another tab marked it at the same moment
        await session.rollback()
    await hub.publish(f"user:{user_id}", "unread.changed", None)
