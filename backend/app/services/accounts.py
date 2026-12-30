"""Removing communities and accounts."""

import secrets

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Block,
    ChannelRead,
    Community,
    ConnectedAccount,
    DiscordPost,
    Follow,
    Invite,
    Issue,
    Membership,
    Notification,
    Repository,
    Upload,
    User,
)


async def delete_community(session: AsyncSession, community: Community) -> None:
    """Does not commit."""
    # Issues hold a RESTRICT reference to their discussion channel, so they go first.
    repos = select(Repository.id).where(Repository.community_id == community.id)
    await session.execute(delete(Issue).where(Issue.repository_id.in_(repos)))
    await session.execute(delete(Repository).where(Repository.community_id == community.id))
    await session.execute(delete(Community).where(Community.id == community.id))


async def delete_account(session: AsyncSession, user: User) -> list[ConnectedAccount]:
    """Erase personal data. What they wrote in shared places stays, as "Deleted user".

    Returns the unlinked accounts so the caller can revoke their tokens. Does not commit.
    """
    accounts = list(
        await session.scalars(select(ConnectedAccount).where(ConnectedAccount.user_id == user.id))
    )
    joined = select(Membership.community_id).where(Membership.user_id == user.id)
    await session.execute(
        update(Community)
        .where(Community.id.in_(joined))
        .values(member_count=Community.member_count - 1)
        .execution_options(synchronize_session=False)
    )
    await session.execute(delete(Membership).where(Membership.user_id == user.id))
    await session.execute(
        delete(Follow).where(or_(Follow.follower_id == user.id, Follow.followee_id == user.id))
    )
    await session.execute(delete(Invite).where(Invite.created_by_id == user.id))
    await session.execute(
        delete(Block).where(or_(Block.blocker_id == user.id, Block.blocked_id == user.id))
    )
    await session.execute(
        delete(Notification).where(
            or_(Notification.user_id == user.id, Notification.actor_id == user.id)
        )
    )
    await session.execute(delete(ChannelRead).where(ChannelRead.user_id == user.id))
    await session.execute(
        delete(Upload).where(Upload.owner_id == user.id, Upload.message_id.is_(None))
    )
    await session.execute(delete(DiscordPost).where(DiscordPost.user_id == user.id))
    await session.execute(
        delete(ConnectedAccount)
        .where(ConnectedAccount.user_id == user.id)
        .execution_options(synchronize_session=False)
    )
    tag = secrets.token_hex(8)
    user.username = f"deleted_{tag}"
    user.email = f"{tag}@deleted.invalid"
    user.display_name = "Deleted user"
    user.password_hash = ""  # marks the account as deleted, see User.is_deleted
    user.avatar_url = user.github_username = None
    user.bio = ""
    user.email_verified_at = None
    user.skills = []
    user.token_version += 1
    return accounts
