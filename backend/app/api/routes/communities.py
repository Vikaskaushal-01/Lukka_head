import re
import secrets
import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentUser,
    SessionDep,
    forbidden,
    get_community_by_slug,
    get_membership,
    not_found,
    require_role,
)
from app.models import (
    ROLE_RANK,
    ActivityEvent,
    Channel,
    ChannelKind,
    Community,
    MemberRole,
    Membership,
    User,
)
from app.realtime import voice
from app.realtime.hub import hub
from app.schemas.community import (
    ActivityOut,
    ChannelCreate,
    ChannelOut,
    ChannelUpdate,
    CommunityCreate,
    CommunityDetail,
    CommunityOut,
    CommunityUpdate,
    MemberOut,
    RoleUpdate,
    TransferIn,
)
from app.schemas.user import UserPublic
from app.services.accounts import delete_community
from app.services.activity import publish_activity, record_activity

router = APIRouter(prefix="/communities", tags=["communities"])

DEFAULT_CHANNELS = [
    ("announcements", ChannelKind.ANNOUNCEMENT, "Project news and releases"),
    ("general", ChannelKind.TEXT, "Talk about anything"),
    ("help", ChannelKind.TEXT, "Ask questions, get unstuck"),
    ("lounge", ChannelKind.VOICE, ""),
]


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40].strip("-")
    return slug if len(slug) >= 3 else f"community-{secrets.token_hex(3)}"


async def _unique_slug(session: AsyncSession, base: str) -> str:
    slug = base
    while await session.scalar(select(Community.id).where(Community.slug == slug)):
        slug = f"{base}-{secrets.token_hex(2)}"
    return slug


async def _visible_channels(session: AsyncSession, community_id: uuid.UUID) -> list[Channel]:
    return list(
        await session.scalars(
            select(Channel)
            .where(Channel.community_id == community_id, Channel.kind != ChannelKind.THREAD)
            .order_by(Channel.position, Channel.created_at)
        )
    )


# ------------------------------------------------------------------ communities


@router.get("", response_model=list[CommunityOut], summary="Explore public communities")
async def explore(
    session: SessionDep,
    _: CurrentUser,
    q: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=24, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[Community]:
    stmt = select(Community).where(Community.is_public.is_(True))
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(func.lower(Community.name).like(like), func.lower(Community.description).like(like))
        )
    stmt = stmt.order_by(Community.member_count.desc(), Community.created_at.desc())
    return list(await session.scalars(stmt.limit(limit).offset(offset)))


@router.get("/mine", response_model=list[CommunityOut])
async def my_communities(session: SessionDep, user: CurrentUser) -> list[Community]:
    stmt = (
        select(Community)
        .join(Membership, Membership.community_id == Community.id)
        .where(Membership.user_id == user.id)
        .order_by(Membership.joined_at)
    )
    return list(await session.scalars(stmt))


@router.post("", response_model=CommunityDetail, status_code=status.HTTP_201_CREATED)
async def create_community(
    body: CommunityCreate, session: SessionDep, user: CurrentUser
) -> CommunityDetail:
    if body.slug:
        if await session.scalar(select(Community.id).where(Community.slug == body.slug)):
            raise HTTPException(status.HTTP_409_CONFLICT, "That URL is already taken")
        slug = body.slug
    else:
        slug = await _unique_slug(session, _slugify(body.name))

    community = Community(
        slug=slug,
        name=body.name.strip(),
        description=body.description,
        is_public=body.is_public,
        owner_id=user.id,
        member_count=1,
    )
    session.add(community)
    await session.flush()
    session.add(Membership(community_id=community.id, user_id=user.id, role=MemberRole.OWNER))
    for position, (name, kind, topic) in enumerate(DEFAULT_CHANNELS):
        session.add(
            Channel(community_id=community.id, name=name, kind=kind, topic=topic, position=position)
        )
    event = record_activity(session, community.id, user, "community.created", {"name": body.name})
    await session.commit()
    await publish_activity(event)
    return await get_community(community.slug, session, user)


@router.get("/{slug}", response_model=CommunityDetail)
async def get_community(slug: str, session: SessionDep, user: CurrentUser) -> CommunityDetail:
    community = await get_community_by_slug(session, slug)
    membership = await get_membership(session, community.id, user.id)
    if membership is None and not community.is_public:
        raise not_found("Community")
    detail = CommunityDetail.model_validate(community)
    if membership is not None:
        detail.my_role = membership.role
        detail.channels = [
            ChannelOut.model_validate(c) for c in await _visible_channels(session, community.id)
        ]
    return detail


@router.patch("/{slug}", response_model=CommunityDetail)
async def update_community(
    slug: str, body: CommunityUpdate, session: SessionDep, user: CurrentUser
) -> CommunityDetail:
    community = await get_community_by_slug(session, slug)
    await require_role(session, community, user, MemberRole.ADMIN)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(community, field, value)
    await session.commit()
    return await get_community(slug, session, user)


@router.delete("/{slug}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_community(slug: str, session: SessionDep, user: CurrentUser) -> None:
    community = await get_community_by_slug(session, slug)
    await require_role(session, community, user, MemberRole.OWNER)
    await delete_community(session, community)
    await session.commit()


@router.post("/{slug}/transfer", response_model=CommunityDetail, summary="Hand over ownership")
async def transfer(
    slug: str, body: TransferIn, session: SessionDep, user: CurrentUser
) -> CommunityDetail:
    community = await get_community_by_slug(session, slug)
    mine = await require_role(session, community, user, MemberRole.OWNER)
    target = await get_membership(session, community.id, body.user_id)
    if target is None or target.user_id == user.id:
        raise not_found("Member")
    mine.role, target.role = MemberRole.ADMIN, MemberRole.OWNER
    community.owner_id = target.user_id
    await session.commit()
    return await get_community(slug, session, user)


@router.post("/{slug}/join", response_model=CommunityDetail)
async def join(slug: str, session: SessionDep, user: CurrentUser) -> CommunityDetail:
    community = await get_community_by_slug(session, slug)
    if await get_membership(session, community.id, user.id) is None:
        if not community.is_public:
            # Private communities are joined through an invite, see routes/invites.py.
            raise not_found("Community")
        await add_member(session, community, user)
    return await get_community(slug, session, user)


async def add_member(session: AsyncSession, community: Community, user: User) -> None:
    session.add(Membership(community_id=community.id, user_id=user.id))
    try:
        await session.flush()
    except IntegrityError:  # a parallel request just added them
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "You're already a member")
    await session.execute(
        update(Community)
        .where(Community.id == community.id)
        .values(member_count=Community.member_count + 1)
    )
    event = record_activity(session, community.id, user, "member.joined")
    await session.commit()
    await session.refresh(community)
    await publish_activity(event)


@router.post("/{slug}/leave", status_code=status.HTTP_204_NO_CONTENT)
async def leave(slug: str, session: SessionDep, user: CurrentUser) -> None:
    community = await get_community_by_slug(session, slug)
    membership = await require_role(session, community, user)
    if membership.role == MemberRole.OWNER:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Owners must transfer ownership first")
    await _remove_member(session, community, membership)


async def _remove_member(session: AsyncSession, community: Community, m: Membership) -> None:
    await session.delete(m)
    await session.execute(
        update(Community)
        .where(Community.id == community.id)
        .values(member_count=Community.member_count - 1)
    )
    channels = select(Channel.id).where(Channel.community_id == community.id)
    channel_ids = [str(c) for c in await session.scalars(channels)]
    await session.commit()
    # Cut live updates and calls now, not at the next reconnect.
    topics = [f"{kind}:{c}" for c in channel_ids for kind in ("channel", "voice")]
    await hub.revoke(str(m.user_id), [f"community:{community.id}", *topics])
    await voice.remove_user(community.id, channel_ids, str(m.user_id))
    await hub.publish(f"user:{m.user_id}", "community.left", {"slug": community.slug})


# ---------------------------------------------------------------------- members


@router.get("/{slug}/members", response_model=list[MemberOut])
async def members(
    slug: str,
    session: SessionDep,
    user: CurrentUser,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[MemberOut]:
    community = await get_community_by_slug(session, slug)
    await require_role(session, community, user)
    rows = await session.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.community_id == community.id)
        .order_by(Membership.joined_at)
        .limit(limit)
        .offset(offset)
    )
    return [
        MemberOut(user=UserPublic.model_validate(u), role=m.role, joined_at=m.joined_at)
        for m, u in rows
    ]


async def _target_membership(
    session: AsyncSession, community: Community, actor: Membership, target_id: uuid.UUID
) -> Membership:
    target = await get_membership(session, community.id, target_id)
    if target is None:
        raise not_found("Member")
    if ROLE_RANK[actor.role] <= ROLE_RANK[target.role]:
        raise forbidden("You can only manage members below your role")
    return target


@router.patch("/{slug}/members/{user_id}", response_model=MemberOut)
async def set_role(
    slug: str, user_id: uuid.UUID, body: RoleUpdate, session: SessionDep, user: CurrentUser
) -> MemberOut:
    community = await get_community_by_slug(session, slug)
    actor = await require_role(session, community, user, MemberRole.ADMIN)
    target = await _target_membership(session, community, actor, user_id)
    if ROLE_RANK[body.role] >= ROLE_RANK[actor.role]:
        raise forbidden("You can only grant roles below your own")
    target.role = body.role
    await session.commit()
    member_user = await session.get(User, user_id)
    return MemberOut(
        user=UserPublic.model_validate(member_user), role=target.role, joined_at=target.joined_at
    )


@router.delete("/{slug}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def kick(slug: str, user_id: uuid.UUID, session: SessionDep, user: CurrentUser) -> None:
    community = await get_community_by_slug(session, slug)
    actor = await require_role(session, community, user, MemberRole.MODERATOR)
    target = await _target_membership(session, community, actor, user_id)
    await _remove_member(session, community, target)


@router.get("/{slug}/voice", summary="Who is in each voice channel")
async def voice_rosters(
    slug: str, session: SessionDep, user: CurrentUser
) -> dict[uuid.UUID, list[UserPublic]]:
    community = await get_community_by_slug(session, slug)
    await require_role(session, community, user)
    channels = await _visible_channels(session, community.id)
    return {
        c.id: [p["user"] for p in await voice.peers(str(c.id))]
        for c in channels
        if c.kind == ChannelKind.VOICE
    }


# --------------------------------------------------------------------- activity


@router.get("/{slug}/activity", response_model=list[ActivityOut])
async def activity(
    slug: str,
    session: SessionDep,
    user: CurrentUser,
    limit: int = Query(default=30, ge=1, le=100),
) -> list[ActivityEvent]:
    community = await get_community_by_slug(session, slug)
    if not community.is_public:
        await require_role(session, community, user)
    stmt = (
        select(ActivityEvent)
        .where(ActivityEvent.community_id == community.id)
        .order_by(ActivityEvent.created_at.desc())
        .limit(limit)
    )
    return list(await session.scalars(stmt))


# --------------------------------------------------------------------- channels


@router.post("/{slug}/channels", response_model=ChannelOut, status_code=status.HTTP_201_CREATED)
async def create_channel(
    slug: str, body: ChannelCreate, session: SessionDep, user: CurrentUser
) -> Channel:
    community = await get_community_by_slug(session, slug)
    await require_role(session, community, user, MemberRole.ADMIN)
    if body.kind in (ChannelKind.THREAD, ChannelKind.DIRECT):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can't create this kind of channel")
    max_pos = await session.scalar(
        select(func.max(Channel.position)).where(Channel.community_id == community.id)
    )
    channel = Channel(
        community_id=community.id,
        name=body.name,
        kind=body.kind,
        topic=body.topic,
        position=(max_pos or 0) + 1,
    )
    session.add(channel)
    await session.commit()
    await hub.publish(
        f"community:{community.id}",
        "channel.created",
        ChannelOut.model_validate(channel).model_dump(mode="json"),
    )
    return channel


async def _admin_channel(
    session: AsyncSession, slug: str, channel_id: uuid.UUID, user: User
) -> tuple[Community, Channel]:
    community = await get_community_by_slug(session, slug)
    await require_role(session, community, user, MemberRole.ADMIN)
    channel = await session.get(Channel, channel_id)
    hidden = channel is None or channel.kind == ChannelKind.THREAD
    if hidden or channel.community_id != community.id:
        raise not_found("Channel")
    return community, channel


@router.patch("/{slug}/channels/{channel_id}", response_model=ChannelOut)
async def update_channel(
    slug: str, channel_id: uuid.UUID, body: ChannelUpdate, session: SessionDep, user: CurrentUser
) -> Channel:
    community, channel = await _admin_channel(session, slug, channel_id, user)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(channel, field, value)
    await session.commit()
    await hub.publish(
        f"community:{community.id}",
        "channel.updated",
        ChannelOut.model_validate(channel).model_dump(mode="json"),
    )
    return channel


@router.delete("/{slug}/channels/{channel_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_channel(
    slug: str, channel_id: uuid.UUID, session: SessionDep, user: CurrentUser
) -> None:
    community, channel = await _admin_channel(session, slug, channel_id, user)
    await session.delete(channel)
    await session.commit()
    await hub.publish(f"community:{community.id}", "channel.deleted", {"id": str(channel_id)})
