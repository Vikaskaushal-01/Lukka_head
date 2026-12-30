import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models import ChannelKind, MemberRole
from app.schemas.user import ORM, UserPublic

SLUG_PATTERN = r"^[a-z0-9](?:[a-z0-9-]{1,46}[a-z0-9])?$"


class CommunityCreate(BaseModel):
    name: str = Field(min_length=2, max_length=64)
    slug: str | None = Field(default=None, pattern=SLUG_PATTERN)
    description: str = Field(default="", max_length=2000)
    is_public: bool = True


class CommunityUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=64)
    description: str | None = Field(default=None, max_length=2000)
    icon_url: str | None = Field(default=None, max_length=512)
    is_public: bool | None = None


class CommunityOut(ORM):
    id: uuid.UUID
    slug: str
    name: str
    description: str
    icon_url: str | None
    is_public: bool
    owner_id: uuid.UUID
    member_count: int
    created_at: datetime


class ChannelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9-_]*$")
    kind: ChannelKind = ChannelKind.TEXT
    topic: str = Field(default="", max_length=1024)


class ChannelUpdate(BaseModel):
    name: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9-_]*$"
    )
    topic: str | None = Field(default=None, max_length=1024)
    position: int | None = Field(default=None, ge=0)


class ChannelOut(ORM):
    id: uuid.UUID
    community_id: uuid.UUID
    name: str
    kind: ChannelKind
    topic: str
    position: int


class CommunityDetail(CommunityOut):
    my_role: MemberRole | None = None
    channels: list[ChannelOut] = []


class MemberOut(BaseModel):
    user: UserPublic
    role: MemberRole
    joined_at: datetime


class RoleUpdate(BaseModel):
    role: MemberRole


class TransferIn(BaseModel):
    user_id: uuid.UUID


class InviteCreate(BaseModel):
    expires_in_days: int = Field(default=7, ge=1, le=30)
    max_uses: int | None = Field(default=None, ge=1, le=1000)


class InviteOut(ORM):
    code: str
    expires_at: datetime
    max_uses: int | None


class InvitePreview(ORM):
    slug: str
    name: str
    description: str
    icon_url: str | None
    member_count: int


class ActivityOut(ORM):
    id: uuid.UUID
    kind: str
    data: dict[str, Any]
    actor: UserPublic
    created_at: datetime
