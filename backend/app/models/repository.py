import enum
import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedMixin, IdMixin, str_enum
from app.models.user import User


class RepoSource(enum.StrEnum):
    NATIVE = "native"  # hosted by DevNex (git hosting lands in a later phase)
    GITHUB = "github"  # linked to an existing GitHub repository


class IssueState(enum.StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class Repository(IdMixin, CreatedMixin, Base):
    __tablename__ = "repositories"
    __table_args__ = (UniqueConstraint("community_id", "name"),)

    community_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("communities.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[RepoSource] = mapped_column(str_enum(RepoSource), default=RepoSource.NATIVE)
    github_full_name: Mapped[str | None] = mapped_column(String(140))
    html_url: Mapped[str | None] = mapped_column(String(512))
    default_branch: Mapped[str] = mapped_column(String(100), default="main")
    language: Mapped[str | None] = mapped_column(String(50))
    stars: Mapped[int] = mapped_column(default=0)
    issue_counter: Mapped[int] = mapped_column(default=0)
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class Issue(IdMixin, CreatedMixin, Base):
    __tablename__ = "issues"
    __table_args__ = (UniqueConstraint("repository_id", "number"),)

    repository_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), index=True
    )
    number: Mapped[int]
    title: Mapped[str] = mapped_column(String(256))
    body: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[IssueState] = mapped_column(str_enum(IssueState), default=IssueState.OPEN)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    # Every issue gets its own discussion channel: code, people and talk stay connected.
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("channels.id", ondelete="RESTRICT"))
    closed_at: Mapped[datetime | None]

    author: Mapped[User] = relationship(lazy="joined")
