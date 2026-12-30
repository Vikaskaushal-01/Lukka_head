from typing import Annotated

from fastapi import APIRouter, Depends, Path, status

from app.api.deps import CurrentUser, SessionDep
from app.models import Provider
from app.schemas.integrations import (
    GitHubCommentCreate,
    GitHubIssueCreate,
    GitHubItemDetail,
    GitHubItemOut,
    GitHubLineComment,
    GitHubMerge,
    GitHubPullFiles,
    GitHubRepoOut,
    GitHubRepoOverview,
    GitHubReviewCreate,
    GitHubStateUpdate,
    GitHubWorkOut,
)
from app.services import github_user, oauth

router = APIRouter(prefix="/github", tags=["github"])


async def _token(session: SessionDep, user: CurrentUser) -> str:
    return await oauth.access_token(
        session, await oauth.require_account(session, user, Provider.GITHUB)
    )


Token = Annotated[str, Depends(_token)]


def _repo(
    owner: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,39}$")],
    # Not all dots, which would change the API path.
    name: Annotated[str, Path(pattern=r"^[A-Za-z0-9._-]*[A-Za-z0-9_-][A-Za-z0-9._-]*$")],
) -> str:
    return f"{owner}/{name}"


Repo = Annotated[str, Depends(_repo)]
Number = Annotated[int, Path(ge=1)]
ITEM = "/repos/{owner}/{name}/items/{number}"


@router.get("/repos", response_model=list[GitHubRepoOut])
async def repos(token: Token) -> list[dict]:
    return await github_user.list_repos(token)


@router.get("/work", response_model=GitHubWorkOut, summary="Open work waiting on me")
async def work(token: Token) -> dict:
    return await github_user.my_work(token)


@router.post("/issues", response_model=GitHubItemOut, status_code=status.HTTP_201_CREATED)
async def create_issue(body: GitHubIssueCreate, token: Token) -> dict:
    return await github_user.create_issue(token, body.repo, body.title, body.body)


@router.get("/repos/{owner}/{name}", response_model=GitHubRepoOverview)
async def repo(repo: Repo, token: Token) -> dict:
    return await github_user.repo_overview(token, repo)


@router.get(ITEM, response_model=GitHubItemDetail, summary="An issue or pull request")
async def item(repo: Repo, number: Number, token: Token) -> dict:
    return await github_user.item_detail(token, repo, number)


@router.post(ITEM + "/comments", status_code=status.HTTP_204_NO_CONTENT)
async def comment(repo: Repo, number: Number, body: GitHubCommentCreate, token: Token) -> None:
    await github_user.comment(token, repo, number, body.body)


@router.patch(ITEM, status_code=status.HTTP_204_NO_CONTENT)
async def set_state(repo: Repo, number: Number, body: GitHubStateUpdate, token: Token) -> None:
    await github_user.set_state(token, repo, number, body.state)


@router.post(ITEM + "/reviews", status_code=status.HTTP_204_NO_CONTENT)
async def review(repo: Repo, number: Number, body: GitHubReviewCreate, token: Token) -> None:
    await github_user.review(token, repo, number, body.event, body.body, body.sha)


@router.post(ITEM + "/merge", status_code=status.HTTP_204_NO_CONTENT)
async def merge(repo: Repo, number: Number, body: GitHubMerge, token: Token) -> None:
    await github_user.merge(token, repo, number, body.method, body.sha)


@router.get(ITEM + "/files", response_model=GitHubPullFiles, summary="Changes in a pull request")
async def pull_files(repo: Repo, number: Number, token: Token) -> dict:
    return await github_user.pull_files(token, repo, number)


@router.post(ITEM + "/line-comments", status_code=status.HTTP_204_NO_CONTENT)
async def comment_on_line(
    repo: Repo, number: Number, body: GitHubLineComment, token: Token
) -> None:
    await github_user.comment_on_line(token, repo, number, **body.model_dump())
