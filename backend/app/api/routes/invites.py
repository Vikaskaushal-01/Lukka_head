import secrets
from datetime import timedelta

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentUser,
    SessionDep,
    get_community_by_slug,
    get_membership,
    require_role,
)
from app.api.routes.communities import add_member, get_community
from app.models import Community, Invite, MemberRole
from app.models.base import utcnow
from app.schemas.community import CommunityDetail, InviteCreate, InviteOut, InvitePreview

router = APIRouter(tags=["invites"])


def _usable():
    return Invite.expires_at > utcnow(), or_(
        Invite.max_uses.is_(None), Invite.uses < Invite.max_uses
    )


@router.post(
    "/communities/{slug}/invites", response_model=InviteOut, status_code=status.HTTP_201_CREATED
)
async def create_invite(
    slug: str, body: InviteCreate, session: SessionDep, user: CurrentUser
) -> Invite:
    community = await get_community_by_slug(session, slug)
    await require_role(session, community, user, MemberRole.MODERATOR)
    invite = Invite(
        code=secrets.token_urlsafe(9),
        community_id=community.id,
        created_by_id=user.id,
        expires_at=utcnow() + timedelta(days=body.expires_in_days),
        max_uses=body.max_uses,
        uses=0,
    )
    session.add(invite)
    await session.commit()
    return invite


@router.delete("/communities/{slug}/invites", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invites(slug: str, session: SessionDep, user: CurrentUser) -> None:
    """Turn off every invite link of the community."""
    community = await get_community_by_slug(session, slug)
    await require_role(session, community, user, MemberRole.ADMIN)
    await session.execute(
        update(Invite).where(Invite.community_id == community.id).values(expires_at=utcnow())
    )
    await session.commit()


async def _community_of(session: AsyncSession, code: str) -> Community:
    community = await session.scalar(
        select(Community)
        .join(Invite, Invite.community_id == Community.id)
        .where(Invite.code == code, *_usable())
    )
    if community is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This invite is invalid or has expired")
    return community


@router.get("/invites/{code}", response_model=InvitePreview)
async def preview(code: str, session: SessionDep, _: CurrentUser) -> Community:
    return await _community_of(session, code)


@router.post("/invites/{code}/accept", response_model=CommunityDetail)
async def accept(code: str, session: SessionDep, user: CurrentUser) -> CommunityDetail:
    community = await _community_of(session, code)
    if await get_membership(session, community.id, user.id) is None:
        # Conditional update, so two people can't both take the last use.
        used = await session.execute(
            update(Invite)
            .where(Invite.code == code, *_usable())
            .values(uses=Invite.uses + 1)
            .execution_options(synchronize_session=False)
        )
        if used.rowcount != 1:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "This invite is invalid or has expired")
        await add_member(session, community, user)
    return await get_community(community.slug, session, user)
