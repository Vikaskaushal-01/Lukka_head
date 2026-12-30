import uuid

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Block


async def blocked_with(
    session: AsyncSession, user_id: uuid.UUID, others: list[uuid.UUID]
) -> set[uuid.UUID]:
    """Which of `others` have blocked this user or been blocked by them."""
    rows = await session.execute(
        select(Block.blocker_id, Block.blocked_id).where(
            or_(
                and_(Block.blocker_id == user_id, Block.blocked_id.in_(others)),
                and_(Block.blocked_id == user_id, Block.blocker_id.in_(others)),
            )
        )
    )
    return {b if a == user_id else a for a, b in rows}
