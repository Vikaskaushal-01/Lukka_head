import uuid
from datetime import datetime

from pydantic import BaseModel, Field, computed_field, model_validator

from app.schemas.user import ORM, UserPublic
from app.services import files

MAX_MESSAGE_LENGTH = 4000


class MessageCreate(BaseModel):
    content: str = Field(default="", max_length=MAX_MESSAGE_LENGTH)
    reply_to_id: uuid.UUID | None = None
    upload_ids: list[uuid.UUID] = Field(default=[], max_length=files.MAX_FILES)

    @model_validator(mode="after")
    def _not_empty(self) -> "MessageCreate":
        if not self.content.strip() and not self.upload_ids:
            raise ValueError("Message is empty")
        return self


class AttachmentOut(ORM):
    id: uuid.UUID
    filename: str
    content_type: str
    size: int

    @computed_field
    @property
    def url(self) -> str:
        return files.signed_url(self.id)


class MessageUpdate(BaseModel):
    content: str = Field(max_length=MAX_MESSAGE_LENGTH)


class MessageOut(ORM):
    id: uuid.UUID
    channel_id: uuid.UUID
    author: UserPublic
    content: str
    reply_to_id: uuid.UUID | None
    created_at: datetime
    edited_at: datetime | None
    attachments: list[AttachmentOut] = []
