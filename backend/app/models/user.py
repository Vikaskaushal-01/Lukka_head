import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedMixin, IdMixin, utcnow


class User(IdMixin, CreatedMixin, Base):
    __tablename__ = "users"
    # GIN index powers skill-based developer discovery (JSONB @> on Postgres).
    __table_args__ = (Index("ix_users_skills_gin", "skills", postgresql_using="gin"),)

    username: Mapped[str] = mapped_column(String(32), unique=True, index=True)  # lowercase
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)  # lowercase
    display_name: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(255))
    avatar_url: Mapped[str | None] = mapped_column(String(512))
    bio: Mapped[str] = mapped_column(Text, default="")
    skills: Mapped[list[str]] = mapped_column(default=list)
    github_username: Mapped[str | None] = mapped_column(String(39))
    email_verified_at: Mapped[datetime | None]
    # Bumped to invalidate every refresh token ("log out everywhere").
    token_version: Mapped[int] = mapped_column(default=0)

    @property
    def is_deleted(self) -> bool:
        return not self.password_hash


class Follow(Base):
    __tablename__ = "follows"

    follower_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    followee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
