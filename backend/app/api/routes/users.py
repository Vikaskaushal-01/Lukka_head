from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import String, cast, delete, func, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, SessionDep, forbidden, not_found
from app.models import Block, Follow, User
from app.schemas.user import UserMe, UserProfile, UserPublic, UserUpdate
from app.services import notifications
from app.services.blocks import blocked_with

router = APIRouter(prefix="/users", tags=["users"])


async def build_profile(session: AsyncSession, user: User, viewer: User | None) -> UserProfile:
    followers = await session.scalar(
        select(func.count()).select_from(Follow).where(Follow.followee_id == user.id)
    )
    following = await session.scalar(
        select(func.count()).select_from(Follow).where(Follow.follower_id == user.id)
    )
    is_following = is_blocked = False
    if viewer is not None and viewer.id != user.id:
        is_following = (await session.get(Follow, (viewer.id, user.id))) is not None
        is_blocked = (await session.get(Block, (viewer.id, user.id))) is not None
    return UserProfile(
        **UserProfile.model_validate(user).model_dump(
            exclude={"followers", "following", "is_following", "is_blocked"}
        ),
        followers=followers or 0,
        following=following or 0,
        is_following=is_following,
        is_blocked=is_blocked,
    )


async def build_me(session: AsyncSession, user: User) -> UserMe:
    profile = await build_profile(session, user, viewer=user)
    return UserMe(
        **profile.model_dump(),
        email=user.email,
        email_verified=user.email_verified_at is not None,
    )


async def get_by_username(session: AsyncSession, username: str) -> User:
    user = await session.scalar(select(User).where(User.username == username.lower()))
    if user is None or user.is_deleted:
        raise not_found("User")
    return user


@router.get("/me", response_model=UserMe)
async def me(user: CurrentUser, session: SessionDep) -> UserMe:
    return await build_me(session, user)


@router.patch("/me", response_model=UserMe)
async def update_me(body: UserUpdate, user: CurrentUser, session: SessionDep) -> UserMe:
    for field, value in body.model_dump(exclude_unset=True).items():
        if field == "skills" and value is not None:
            value = list(dict.fromkeys(value))  # de-duplicate, keep order
        setattr(user, field, value)
    await session.commit()
    return await me(user, session)


@router.get("", response_model=list[UserPublic], summary="Discover developers")
async def search_users(
    session: SessionDep,
    _: CurrentUser,
    q: str | None = Query(default=None, max_length=64),
    skill: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=20, ge=1, le=50),
) -> list[User]:
    stmt = (
        select(User).where(User.password_hash != "").order_by(User.created_at.desc()).limit(limit)
    )
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(User.username.like(like), func.lower(User.display_name).like(like)))
    if skill:
        skill = skill.lower()
        if session.bind.dialect.name == "postgresql":
            stmt = stmt.where(cast(User.skills, JSONB).contains([skill]))  # JSONB @>, GIN-indexable
        else:
            stmt = stmt.where(cast(User.skills, String).like(f'%"{skill}"%'))
    return list(await session.scalars(stmt))


@router.get("/{username}", response_model=UserProfile)
async def get_profile(username: str, viewer: CurrentUser, session: SessionDep) -> UserProfile:
    return await build_profile(session, await get_by_username(session, username), viewer)


@router.post("/{username}/follow", status_code=status.HTTP_204_NO_CONTENT)
async def follow(username: str, viewer: CurrentUser, session: SessionDep) -> None:
    target = await get_by_username(session, username)
    if target.id == viewer.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can't follow yourself")
    if await session.get(Follow, (viewer.id, target.id)) is None:
        if await blocked_with(session, viewer.id, [target.id]):
            raise forbidden("You can't follow this person")
        session.add(Follow(follower_id=viewer.id, followee_id=target.id))
        item = notifications.record(
            session, target.id, viewer, "follow", link=f"/u/{viewer.username}"
        )
        await session.commit()
        await notifications.publish([item])


@router.delete("/{username}/follow", status_code=status.HTTP_204_NO_CONTENT)
async def unfollow(username: str, viewer: CurrentUser, session: SessionDep) -> None:
    target = await get_by_username(session, username)
    await session.execute(
        delete(Follow).where(Follow.follower_id == viewer.id, Follow.followee_id == target.id)
    )
    await session.commit()


@router.post("/{username}/block", status_code=status.HTTP_204_NO_CONTENT)
async def block(username: str, viewer: CurrentUser, session: SessionDep) -> None:
    """Stops direct messages and notifications both ways, and any following."""
    target = await get_by_username(session, username)
    if target.id == viewer.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can't block yourself")
    await session.execute(
        delete(Follow).where(
            Follow.follower_id.in_([viewer.id, target.id]),
            Follow.followee_id.in_([viewer.id, target.id]),
        )
    )
    if await session.get(Block, (viewer.id, target.id)) is None:
        session.add(Block(blocker_id=viewer.id, blocked_id=target.id))
    await session.commit()


@router.delete("/{username}/block", status_code=status.HTTP_204_NO_CONTENT)
async def unblock(username: str, viewer: CurrentUser, session: SessionDep) -> None:
    target = await get_by_username(session, username)
    await session.execute(
        delete(Block).where(Block.blocker_id == viewer.id, Block.blocked_id == target.id)
    )
    await session.commit()
