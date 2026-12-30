import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.security import TokenError, decode_token
from app.models import (
    ROLE_RANK,
    Channel,
    ChannelKind,
    Community,
    DirectChannel,
    MemberRole,
    Membership,
    User,
)
from app.services.blocks import blocked_with

SessionDep = Annotated[AsyncSession, Depends(get_session)]
_bearer = HTTPBearer(auto_error=False)


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"}
    )


async def user_from_access_token(session: AsyncSession, token: str) -> User | None:
    try:
        payload = decode_token(token, "access")
    except TokenError:
        return None
    user = await session.get(User, payload["sub"])
    return None if user is None or user.is_deleted else user


async def get_current_user(
    session: SessionDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if creds is None:
        raise _unauthorized()
    user = await user_from_access_token(session, creds.credentials)
    if user is None:
        raise _unauthorized("Invalid or expired token")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


# ---------------------------------------------------------------- permissions


def not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


def forbidden(detail: str = "You don't have permission to do that") -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, detail)


async def get_community_by_slug(session: AsyncSession, slug: str) -> Community:
    community = await session.scalar(select(Community).where(Community.slug == slug))
    if community is None:
        raise not_found("Community")
    return community


async def get_membership(
    session: AsyncSession, community_id: uuid.UUID, user_id: uuid.UUID
) -> Membership | None:
    return await session.get(Membership, (community_id, user_id))


async def require_role(
    session: AsyncSession,
    community: Community,
    user: User,
    min_role: MemberRole = MemberRole.MEMBER,
) -> Membership:
    membership = await get_membership(session, community.id, user.id)
    if membership is None:
        # Don't reveal private communities to outsiders.
        if not community.is_public:
            raise not_found("Community")
        raise forbidden("Join this community first")
    if ROLE_RANK[membership.role] < ROLE_RANK[min_role]:
        raise forbidden()
    return membership


async def channel_with_access(
    session: AsyncSession, channel_id: uuid.UUID, user: User, *, write: bool = False
) -> tuple[Channel, Membership | None]:
    """The membership is None in direct conversations, where nobody outranks anybody."""
    channel = await session.get(Channel, channel_id)
    if channel is None:
        raise not_found("Channel")
    if channel.kind == ChannelKind.DIRECT:
        direct = await session.get(DirectChannel, channel.id)
        if direct is None or user.id not in (direct.user_a_id, direct.user_b_id):
            raise not_found("Channel")
        if write:
            other = await session.get(User, direct.other(user.id))
            if other.is_deleted or await blocked_with(session, user.id, [other.id]):
                raise forbidden("You can't message this person")
        return channel, None
    community = await session.get(Community, channel.community_id)
    assert community is not None
    membership = await require_role(session, community, user)
    if write and channel.kind == ChannelKind.ANNOUNCEMENT:
        if ROLE_RANK[membership.role] < ROLE_RANK[MemberRole.MODERATOR]:
            raise forbidden("Only moderators can post announcements")
    if write and channel.kind == ChannelKind.VOICE:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Voice channels have no text chat")
    return channel, membership
