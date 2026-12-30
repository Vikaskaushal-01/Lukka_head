import enum
import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedMixin, IdMixin, str_enum, utcnow


class MemberRole(enum.StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MODERATOR = "moderator"
    MEMBER = "member"


ROLE_RANK = {
    MemberRole.MEMBER: 0,
    MemberRole.MODERATOR: 1,
    MemberRole.ADMIN: 2,
    MemberRole.OWNER: 3,
}


class ChannelKind(enum.StrEnum):
    TEXT = "text"
    VOICE = "voice"
    ANNOUNCEMENT = "announcement"
    # Hidden channels backing an issue / pull request discussion.
    THREAD = "thread"
    # A conversation between two people, see DirectChannel. Has no community.
    DIRECT = "direct"


class Community(IdMixin, CreatedMixin, Base):
    """A Discord-style server. Repositories live inside communities."""

    __tablename__ = "communities"

    slug: Mapped[str] = mapped_column(String(48), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text, default="")
    icon_url: Mapped[str | None] = mapped_column(String(512))
    is_public: Mapped[bool] = mapped_column(default=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    member_count: Mapped[int] = mapped_column(default=0)


class Membership(Base):
    __tablename__ = "memberships"

    community_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("communities.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[MemberRole] = mapped_column(str_enum(MemberRole), default=MemberRole.MEMBER)
    joined_at: Mapped[datetime] = mapped_column(default=utcnow)


class Channel(IdMixin, CreatedMixin, Base):
    __tablename__ = "channels"

    community_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("communities.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[ChannelKind] = mapped_column(str_enum(ChannelKind), default=ChannelKind.TEXT)
    topic: Mapped[str] = mapped_column(Text, default="")
    position: Mapped[int] = mapped_column(default=0)
