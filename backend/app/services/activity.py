import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ActivityEvent, User
from app.realtime.hub import hub
from app.schemas.community import ActivityOut


def record_activity(
    session: AsyncSession,
    community_id: uuid.UUID,
    actor: User,
    kind: str,
    data: dict[str, Any] | None = None,
) -> ActivityEvent:
    """Add an activity event to the session. Call `publish_activity` after commit."""
    event = ActivityEvent(community_id=community_id, actor_id=actor.id, kind=kind, data=data or {})
    event.actor = actor
    session.add(event)
    return event


async def publish_activity(event: ActivityEvent) -> None:
    await hub.publish(
        f"community:{event.community_id}",
        "activity.created",
        ActivityOut.model_validate(event).model_dump(mode="json"),
    )
