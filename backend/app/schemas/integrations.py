from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

from app.models import Provider


class ConnectionOut(BaseModel):
    provider: Provider
    configured: bool  # the server has OAuth credentials for it
    connected: bool
    username: str | None = None
    avatar_url: str | None = None


class AuthorizeOut(BaseModel):
    url: str


class GitHubRepoOut(BaseModel):
    full_name: str
    description: str
    html_url: str
    language: str | None
    stars: int
    open_issues: int
    private: bool
    has_issues: bool
    pushed_at: datetime | None


class GitHubItemOut(BaseModel):
    repo: str
    number: int
    title: str
    html_url: str
    is_pull_request: bool
    updated_at: datetime


class GitHubWorkOut(BaseModel):
    review_requests: list[GitHubItemOut]
    assigned_issues: list[GitHubItemOut]
    my_pull_requests: list[GitHubItemOut]


class GitHubIssueCreate(BaseModel):
    # The name can't be all dots, which would change the API path.
    repo: str = Field(pattern=r"^[A-Za-z0-9_-]{1,39}/[A-Za-z0-9._-]*[A-Za-z0-9_-][A-Za-z0-9._-]*$")
    title: str = Field(min_length=1, max_length=256)
    body: str = Field(default="", max_length=20000)


class GitHubRunOut(BaseModel):
    id: int
    name: str
    title: str
    branch: str | None
    state: str
    html_url: str
    created_at: datetime


class GitHubReleaseOut(BaseModel):
    name: str
    tag: str
    prerelease: bool
    html_url: str
    published_at: datetime | None


class GitHubDiscussionOut(BaseModel):
    number: int
    title: str
    html_url: str
    category: str
    comments: int
    answered: bool
    updated_at: datetime


class GitHubRepoOverview(BaseModel):
    full_name: str
    description: str
    html_url: str
    issues: list[GitHubItemOut]
    pull_requests: list[GitHubItemOut]
    discussions: list[GitHubDiscussionOut]
    runs: list[GitHubRunOut]
    releases: list[GitHubReleaseOut]


class GitHubCommentOut(BaseModel):
    id: int
    author: str
    body: str
    created_at: datetime


class GitHubCheckOut(BaseModel):
    name: str
    state: str
    html_url: str | None


class GitHubReviewOut(BaseModel):
    author: str
    state: str
    body: str
    submitted_at: datetime | None


MergeMethod = Literal["squash", "merge", "rebase"]
Sha = Annotated[str, Field(pattern=r"^[0-9a-f]{40,64}$")]


class GitHubPullOut(BaseModel):
    head_sha: str
    head: str
    base: str
    draft: bool
    merged: bool
    mergeable: bool | None  # None while GitHub is still working it out
    mergeable_state: str
    can_merge: bool
    merge_methods: list[MergeMethod]
    additions: int
    deletions: int
    changed_files: int
    checks: list[GitHubCheckOut]
    reviews: list[GitHubReviewOut]


class GitHubItemDetail(GitHubItemOut):
    state: str
    author: str
    body: str
    labels: list[str]
    created_at: datetime
    comment_count: int
    comments: list[GitHubCommentOut]
    pull: GitHubPullOut | None


class GitHubCommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=20000)


class GitHubStateUpdate(BaseModel):
    state: Literal["open", "closed"]


class GitHubReviewCreate(BaseModel):
    event: Literal["APPROVE", "REQUEST_CHANGES", "COMMENT"]
    body: str = Field(default="", max_length=20000)
    sha: Sha

    @model_validator(mode="after")
    def _body_when_required(self) -> "GitHubReviewCreate":
        if self.event != "APPROVE" and not self.body.strip():
            raise ValueError("Write a comment to go with this review")
        return self


class GitHubFileOut(BaseModel):
    path: str
    previous_path: str | None
    status: str
    additions: int
    deletions: int
    patch: str | None
    html_url: str | None


class GitHubLineCommentOut(GitHubCommentOut):
    path: str
    line: int | None
    side: Literal["LEFT", "RIGHT"]


class GitHubPullFiles(BaseModel):
    files: list[GitHubFileOut]
    comments: list[GitHubLineCommentOut]


class GitHubLineComment(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    line: int = Field(ge=1)
    side: Literal["LEFT", "RIGHT"]
    body: str = Field(min_length=1, max_length=20000)
    sha: Sha


class GitHubMerge(BaseModel):
    method: MergeMethod
    sha: Sha


class DiscordGuildOut(BaseModel):
    id: str
    name: str
    icon_url: str | None
    has_bot: bool
    invite_url: str | None  # set when this user may add the bot


class DiscordChannelOut(BaseModel):
    id: str
    name: str
    topic: str
    kind: Literal["channel", "thread"]
    parent: str | None  # for threads and forum posts
    can_send: bool
    can_poll: bool
    can_attach: bool


class DiscordEventOut(BaseModel):
    id: str
    name: str
    description: str
    location: str | None
    starts_at: datetime
    is_live: bool
    interested: int
    url: str


class DiscordAttachmentOut(BaseModel):
    name: str
    url: str
    is_image: bool


class DiscordReactionOut(BaseModel):
    name: str
    image_url: str | None  # custom server emoji
    count: int


class DiscordReplyOut(BaseModel):
    author: str
    content: str


class DiscordPollAnswerOut(BaseModel):
    text: str
    votes: int


class DiscordPollOut(BaseModel):
    question: str
    answers: list[DiscordPollAnswerOut]
    multiselect: bool
    ends_at: datetime | None
    is_final: bool


class DiscordMessageOut(BaseModel):
    id: str
    author: str
    avatar_url: str | None
    is_bot: bool
    content: str
    attachments: list[DiscordAttachmentOut]
    reactions: list[DiscordReactionOut]
    reply_to: DiscordReplyOut | None
    poll: DiscordPollOut | None
    edited: bool
    created_at: datetime
    url: str
    my_text: str | None = None  # set when the viewer sent it from DevNex and may change it


class DiscordMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=1900)
    reply_to: str | None = Field(default=None, pattern=r"^[0-9]{15,20}$")


class DiscordMessageEdit(BaseModel):
    content: str = Field(min_length=1, max_length=1900)


class DiscordPollCreate(BaseModel):
    question: str = Field(min_length=1, max_length=300)
    answers: list[Annotated[str, Field(min_length=1, max_length=55)]] = Field(
        min_length=2, max_length=10
    )
    hours: int = Field(default=24, ge=1, le=768)
    multiselect: bool = False
