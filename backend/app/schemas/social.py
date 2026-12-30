import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.message import MessageOut
from app.schemas.user import ORM, UserPublic


class NotificationOut(ORM):
    id: uuid.UUID
    kind: str
    actor: UserPublic
    data: dict[str, Any]
    read_at: datetime | None
    created_at: datetime


class UnreadOut(BaseModel):
    channels: list[uuid.UUID]
    communities: list[uuid.UUID]
    direct: list[uuid.UUID]
    notifications: int


class DirectStart(BaseModel):
    username: str = Field(min_length=1, max_length=32)


class DirectOut(BaseModel):
    channel_id: uuid.UUID
    user: UserPublic
    last_message: MessageOut | None
    can_write: bool
