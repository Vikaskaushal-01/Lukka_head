from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentUser,
    SessionDep,
    forbidden,
    get_community_by_slug,
    not_found,
    require_role,
)
from app.models import (
    ROLE_RANK,
    Channel,
    ChannelKind,
    Community,
    Issue,
    IssueState,
    MemberRole,
    Repository,
    RepoSource,
    User,
)
from app.models.base import utcnow
from app.realtime.hub import hub
from app.schemas.repository import (
    IssueCreate,
    IssueOut,
    IssueUpdate,
    RepoCreate,
    RepoImport,
    RepoOut,
)
from app.services import github
from app.services.activity import publish_activity, record_activity

router = APIRouter(prefix="/communities/{slug}/repos", tags=["repositories"])


async def _readable_community(session: AsyncSession, slug: str, user: User) -> Community:
    community = await get_community_by_slug(session, slug)
    if not community.is_public:
        await require_role(session, community, user)
    return community


async def _get_repo(session: AsyncSession, community: Community, name: str) -> Repository:
    repo = await session.scalar(
        select(Repository).where(Repository.community_id == community.id, Repository.name == name)
    )
    if repo is None:
        raise not_found("Repository")
    return repo


async def _save_repo(session: AsyncSession, community: Community, user: User, repo: Repository):
    session.add(repo)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A repository with that name already exists")
    event = record_activity(
        session,
        community.id,
        user,
        "repo.created" if repo.source == RepoSource.NATIVE else "repo.linked",
        {"repo": repo.name, "github": repo.github_full_name},
    )
    await session.commit()
    await publish_activity(event)
    return repo


# ------------------------------------------------------------------ repositories


@router.get("", response_model=list[RepoOut])
async def list_repos(slug: str, session: SessionDep, user: CurrentUser) -> list[Repository]:
    community = await _readable_community(session, slug, user)
    return list(
        await session.scalars(
            select(Repository)
            .where(Repository.community_id == community.id)
            .order_by(Repository.created_at)
        )
    )


@router.post("", response_model=RepoOut, status_code=status.HTTP_201_CREATED)
async def create_repo(
    slug: str, body: RepoCreate, session: SessionDep, user: CurrentUser
) -> Repository:
    community = await get_community_by_slug(session, slug)
    await require_role(session, community, user, MemberRole.ADMIN)
    repo = Repository(
        community_id=community.id,
        name=body.name,
        description=body.description,
        source=RepoSource.NATIVE,
        created_by_id=user.id,
    )
    return await _save_repo(session, community, user, repo)


@router.post("/import", response_model=RepoOut, status_code=status.HTTP_201_CREATED)
async def import_repo(
    slug: str, body: RepoImport, session: SessionDep, user: CurrentUser
) -> Repository:
    """Link an existing public GitHub repository to this community."""
    community = await get_community_by_slug(session, slug)
    await require_role(session, community, user, MemberRole.ADMIN)
    try:
        gh = await github.fetch_repo(body.full_name)
    except github.GitHubError as exc:
        raise HTTPException(exc.status_code, str(exc))
    repo = Repository(
        community_id=community.id,
        name=gh.name,
        description=gh.description,
        source=RepoSource.GITHUB,
        github_full_name=gh.full_name,
        html_url=gh.html_url,
        default_branch=gh.default_branch,
        language=gh.language,
        stars=gh.stars,
        created_by_id=user.id,
    )
    return await _save_repo(session, community, user, repo)


@router.get("/{name}", response_model=RepoOut)
async def get_repo(slug: str, name: str, session: SessionDep, user: CurrentUser) -> Repository:
    community = await _readable_community(session, slug, user)
    return await _get_repo(session, community, name)


@router.get("/{name}/readme", response_model=dict[str, str | None])
async def get_readme(slug: str, name: str, session: SessionDep, user: CurrentUser) -> dict:
    community = await _readable_community(session, slug, user)
    repo = await _get_repo(session, community, name)
    if repo.source != RepoSource.GITHUB or not repo.github_full_name:
        return {"markdown": None}
    try:
        return {"markdown": await github.fetch_readme(repo.github_full_name)}
    except github.GitHubError as exc:
        raise HTTPException(exc.status_code, str(exc))


@router.delete("/{name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_repo(slug: str, name: str, session: SessionDep, user: CurrentUser) -> None:
    community = await get_community_by_slug(session, slug)
    await require_role(session, community, user, MemberRole.ADMIN)
    repo = await _get_repo(session, community, name)
    issues = list(await session.scalars(select(Issue).where(Issue.repository_id == repo.id)))
    thread_ids = [i.channel_id for i in issues]
    for issue in issues:
        await session.delete(issue)
    await session.delete(repo)
    await session.flush()
    for channel_id in thread_ids:
        channel = await session.get(Channel, channel_id)
        if channel is not None:
            await session.delete(channel)
    await session.commit()


# ------------------------------------------------------------------------ issues


@router.get("/{name}/issues", response_model=list[IssueOut])
async def list_issues(
    slug: str,
    name: str,
    session: SessionDep,
    user: CurrentUser,
    state: IssueState | None = Query(default=IssueState.OPEN),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[Issue]:
    community = await _readable_community(session, slug, user)
    repo = await _get_repo(session, community, name)
    stmt = select(Issue).where(Issue.repository_id == repo.id)
    if state is not None:
        stmt = stmt.where(Issue.state == state)
    stmt = stmt.order_by(Issue.number.desc()).limit(limit).offset(offset)
    return list(await session.scalars(stmt))


@router.post("/{name}/issues", response_model=IssueOut, status_code=status.HTTP_201_CREATED)
async def create_issue(
    slug: str, name: str, body: IssueCreate, session: SessionDep, user: CurrentUser
) -> Issue:
    community = await get_community_by_slug(session, slug)
    await require_role(session, community, user)
    repo = await _get_repo(session, community, name)

    # Atomic per-repo counter: safe under concurrent issue creation.
    number = await session.scalar(
        update(Repository)
        .where(Repository.id == repo.id)
        .values(issue_counter=Repository.issue_counter + 1)
        .returning(Repository.issue_counter)
    )
    thread = Channel(
        community_id=community.id,
        name=f"{repo.name}-issue-{number}",
        kind=ChannelKind.THREAD,
        topic=body.title,
    )
    session.add(thread)
    await session.flush()
    issue = Issue(
        repository_id=repo.id,
        number=number,
        title=body.title.strip(),
        body=body.body,
        author_id=user.id,
        channel_id=thread.id,
    )
    issue.author = user
    session.add(issue)
    event = record_activity(
        session,
        community.id,
        user,
        "issue.opened",
        {"repo": repo.name, "number": number, "title": issue.title},
    )
    await session.commit()
    await publish_activity(event)
    return issue


async def _get_issue(session: AsyncSession, repo: Repository, number: int) -> Issue:
    issue = await session.scalar(
        select(Issue).where(Issue.repository_id == repo.id, Issue.number == number)
    )
    if issue is None:
        raise not_found("Issue")
    return issue


@router.get("/{name}/issues/{number}", response_model=IssueOut)
async def get_issue(
    slug: str, name: str, number: int, session: SessionDep, user: CurrentUser
) -> Issue:
    community = await _readable_community(session, slug, user)
    repo = await _get_repo(session, community, name)
    return await _get_issue(session, repo, number)


@router.patch("/{name}/issues/{number}", response_model=IssueOut)
async def update_issue(
    slug: str, name: str, number: int, body: IssueUpdate, session: SessionDep, user: CurrentUser
) -> Issue:
    community = await get_community_by_slug(session, slug)
    membership = await require_role(session, community, user)
    repo = await _get_repo(session, community, name)
    issue = await _get_issue(session, repo, number)
    is_mod = ROLE_RANK[membership.role] >= ROLE_RANK[MemberRole.MODERATOR]
    if issue.author_id != user.id and not is_mod:
        raise forbidden()

    changes = body.model_dump(exclude_unset=True)
    event = None
    if "state" in changes and changes["state"] is not None and changes["state"] != issue.state:
        issue.closed_at = utcnow() if changes["state"] == IssueState.CLOSED else None
        event = record_activity(
            session,
            community.id,
            user,
            f"issue.{'closed' if changes['state'] == IssueState.CLOSED else 'reopened'}",
            {"repo": repo.name, "number": issue.number, "title": issue.title},
        )
    for field, value in changes.items():
        if value is not None:
            setattr(issue, field, value)
    if "title" in changes and changes["title"]:
        thread = await session.get(Channel, issue.channel_id)
        if thread is not None:
            thread.topic = issue.title
    await session.commit()
    if event is not None:
        await publish_activity(event)
    await hub.publish(
        f"channel:{issue.channel_id}",
        "issue.updated",
        IssueOut.model_validate(issue).model_dump(mode="json"),
    )
    return issue
