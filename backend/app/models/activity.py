import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedMixin, IdMixin
from app.models.user import User


class ActivityEvent(IdMixin, CreatedMixin, Base):
    """Feed entry for a community: repo linked, issue opened, member joined..."""

    __tablename__ = "activity_events"
    __table_args__ = (Index("ix_activity_community_created", "community_id", "created_at"),)

    community_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("communities.id", ondelete="CASCADE")
    )
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)

    actor: Mapped[User] = relationship(lazy="joined")
