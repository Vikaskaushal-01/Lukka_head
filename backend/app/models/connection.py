import enum
import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedMixin, IdMixin, str_enum


class Provider(enum.StrEnum):
    GITHUB = "github"
    DISCORD = "discord"


class ConnectedAccount(IdMixin, CreatedMixin, Base):
    """A GitHub or Discord account a user has proven they own through OAuth."""

    __tablename__ = "connected_accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "provider"),
        UniqueConstraint("provider", "provider_user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    provider: Mapped[Provider] = mapped_column(str_enum(Provider))
    provider_user_id: Mapped[str] = mapped_column(String(32))
    username: Mapped[str] = mapped_column(String(64))
    avatar_url: Mapped[str | None] = mapped_column(String(512))
    # Encrypted at rest; never returned by the API.
    access_token_enc: Mapped[str] = mapped_column(Text)
    refresh_token_enc: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None]


class DiscordPost(CreatedMixin, Base):
    """Who sent a message through the bot, so they can edit or delete it later."""

    __tablename__ = "discord_posts"

    message_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    channel_id: Mapped[str] = mapped_column(String(20))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
