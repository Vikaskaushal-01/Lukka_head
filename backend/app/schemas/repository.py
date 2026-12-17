import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models import IssueState, RepoSource
from app.schemas.user import ORM, UserPublic

REPO_NAME_PATTERN = r"^[A-Za-z0-9._-]{1,100}$"


class RepoCreate(BaseModel):
    name: str = Field(pattern=REPO_NAME_PATTERN)
    description: str = Field(default="", max_length=2000)


class RepoImport(BaseModel):
    full_name: str = Field(
        pattern=r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$",
        description="GitHub repository as owner/name",
    )


class RepoOut(ORM):
    id: uuid.UUID
    community_id: uuid.UUID
    name: str
    description: str
    source: RepoSource
    github_full_name: str | None
    html_url: str | None
    default_branch: str
    language: str | None
    stars: int
    created_at: datetime


class IssueCreate(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    body: str = Field(default="", max_length=20000)


class IssueUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=256)
    body: str | None = Field(default=None, max_length=20000)
    state: IssueState | None = None


class IssueOut(ORM):
    id: uuid.UUID
    repository_id: uuid.UUID
    number: int
    title: str
    body: str
    state: IssueState
    author: UserPublic
    channel_id: uuid.UUID
    created_at: datetime
    closed_at: datetime | None
