import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.user import ORM, UserPublic

MAX_MESSAGE_LENGTH = 4000


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)
    reply_to_id: uuid.UUID | None = None


class MessageUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)


class MessageOut(ORM):
    id: uuid.UUID
    channel_id: uuid.UUID
    author: UserPublic
    content: str
    reply_to_id: uuid.UUID | None
    created_at: datetime
    edited_at: datetime | None
