"""GitHub calls made as a connected user (app.services.github covers public repo lookups)."""

import asyncio
from collections.abc import Awaitable
from typing import Any

import httpx

from app.models import Provider
from app.services.integrations import IntegrationError, request
from app.services.oauth import reconnect_error

API = "https://api.github.com"


async def _call(token: str, method: str, path: str, **kwargs: Any) -> Any:
    resp = await request(
        "GitHub",
        method,
        f"{API}{path}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "DevNex",
        },
        **kwargs,
    )
    if resp.status_code >= 400:
        raise _error(resp)
    return resp.json()


def _error(resp: httpx.Response) -> IntegrationError:
    code = resp.status_code
    if code == 401:
        return reconnect_error(Provider.GITHUB)
    if code == 429 or resp.headers.get("x-ratelimit-remaining") == "0":
        return IntegrationError("GitHub rate limit reached, try again shortly", 429)
    if code == 403:
        return IntegrationError("GitHub doesn't allow you to do that on this repository", 403)
    if code == 404:
        return IntegrationError("Not found on GitHub, or DevNex has no access to it", 404)
    if code == 410:
        return IntegrationError("Issues are turned off for this repository", 410)
    if code in (405, 409):  # not 409: that means "reconnect" to the web app
        return IntegrationError(
            "GitHub can't merge this pull request right now. Refresh and check its status", 422
        )
    if code == 422:
        return IntegrationError("GitHub rejected the request", 422)
    return IntegrationError(f"GitHub returned {code}")


async def list_repos(token: str) -> list[dict]:
    repos = await _call(token, "GET", "/user/repos", params={"sort": "pushed", "per_page": 50})
    return [
        {
            "full_name": r["full_name"],
            "description": r.get("description") or "",
            "html_url": r["html_url"],
            "language": r.get("language"),
            "stars": r.get("stargazers_count", 0),
            "open_issues": r.get("open_issues_count", 0),
            "private": r.get("private", False),
            "has_issues": r.get("has_issues", True),
            "pushed_at": r.get("pushed_at"),
        }
        for r in repos
        if not r.get("archived")
    ]


def _item(d: dict, repo: str | None = None) -> dict:
    return {
        "repo": repo or d["repository_url"].split("/repos/", 1)[1],
        "number": d["number"],
        "title": d["title"],
        "html_url": d["html_url"],
        "is_pull_request": "pull_request" in d,
        "updated_at": d["updated_at"],
    }


async def _search(token: str, query: str) -> list[dict]:
    found = await _call(
        token,
        "GET",
        "/search/issues",
        params={"q": f"{query} is:open archived:false", "sort": "updated", "per_page": 20},
    )
    return [_item(d) for d in found["items"]]


async def my_work(token: str) -> dict[str, list[dict]]:
    reviews, assigned, pulls = await asyncio.gather(
        _search(token, "is:pull-request review-requested:@me"),
        _search(token, "is:issue assignee:@me"),
        _search(token, "is:pull-request author:@me"),
    )
    return {"review_requests": reviews, "assigned_issues": assigned, "my_pull_requests": pulls}


async def create_issue(token: str, full_name: str, title: str, body: str) -> dict:
    return _item(
        await _call(
            token, "POST", f"/repos/{full_name}/issues", json={"title": title, "body": body}
        )
    )


async def _optional(call: Awaitable[Any], fallback: Any) -> Any:
    """For parts of a page that a repository may have turned off or closed to this user."""
    try:
        return await call
    except IntegrationError as exc:
        if exc.status_code in (403, 404):
            return fallback
        raise


_DISCUSSIONS = """query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    discussions(first: 10, orderBy: {field: UPDATED_AT, direction: DESC}) {
      nodes { number title url updatedAt isAnswered category { name } comments { totalCount } }
    }
  }
}"""


async def _discussions(token: str, repo: str) -> list[dict]:
    """Only GitHub's GraphQL API has these."""
    owner, name = repo.split("/")
    body = {"query": _DISCUSSIONS, "variables": {"owner": owner, "name": name}}
    data = (await _call(token, "POST", "/graphql", json=body)).get("data") or {}
    nodes = ((data.get("repository") or {}).get("discussions") or {}).get("nodes") or []
    return [
        {
            "number": d["number"],
            "title": d["title"],
            "html_url": d["url"],
            "category": (d.get("category") or {}).get("name") or "",
            "comments": d["comments"]["totalCount"],
            "answered": bool(d.get("isAnswered")),
            "updated_at": d["updatedAt"],
        }
        for d in nodes
    ]


async def repo_overview(token: str, repo: str) -> dict:
    info, items, runs, releases, discussions = await asyncio.gather(
        _call(token, "GET", f"/repos/{repo}"),
        _optional(_call(token, "GET", f"/repos/{repo}/issues", params={"per_page": 100}), []),
        _optional(_call(token, "GET", f"/repos/{repo}/actions/runs", params={"per_page": 10}), {}),
        _optional(_call(token, "GET", f"/repos/{repo}/releases", params={"per_page": 5}), []),
        _optional(_discussions(token, repo), []),
    )
    open_items = [_item(d, repo) for d in items]  # GitHub lists pull requests as issues too
    return {
        "full_name": info["full_name"],
        "description": info.get("description") or "",
        "html_url": info["html_url"],
        "issues": [i for i in open_items if not i["is_pull_request"]],
        "pull_requests": [i for i in open_items if i["is_pull_request"]],
        "discussions": discussions,
        "runs": [
            {
                "id": r["id"],
                "name": r.get("name") or "Workflow",
                "title": r.get("display_title") or "",
                "branch": r.get("head_branch"),
                "state": r.get("conclusion") or r["status"],
                "html_url": r["html_url"],
                "created_at": r["created_at"],
            }
            for r in runs.get("workflow_runs", [])
        ],
        "releases": [
            {
                "name": r.get("name") or r["tag_name"],
                "tag": r["tag_name"],
                "prerelease": r.get("prerelease", False),
                "html_url": r["html_url"],
                "published_at": r.get("published_at"),
            }
            for r in releases
        ],
    }


def _login(d: dict) -> str:
    return (d.get("user") or {}).get("login") or "ghost"  # deleted GitHub accounts


async def _pull_details(token: str, repo: str, number: int) -> dict:
    pull, reviews = await asyncio.gather(
        _call(token, "GET", f"/repos/{repo}/pulls/{number}"),
        _call(token, "GET", f"/repos/{repo}/pulls/{number}/reviews", params={"per_page": 100}),
    )
    sha = pull["head"]["sha"]
    checks = await _optional(
        _call(token, "GET", f"/repos/{repo}/commits/{sha}/check-runs", params={"per_page": 100}),
        {},
    )
    base = pull["base"]["repo"]
    methods = [
        m
        for m, flag in (
            ("squash", "allow_squash_merge"),
            ("merge", "allow_merge_commit"),
            ("rebase", "allow_rebase_merge"),
        )
        if base.get(flag, True)
    ]
    return {
        "head_sha": sha,
        "head": pull["head"]["label"],
        "base": pull["base"]["ref"],
        "draft": pull.get("draft", False),
        "merged": pull["merged"],
        "mergeable": pull.get("mergeable"),
        "mergeable_state": pull.get("mergeable_state") or "unknown",
        "can_merge": bool((base.get("permissions") or {}).get("push")),
        "merge_methods": methods,
        "additions": pull["additions"],
        "deletions": pull["deletions"],
        "changed_files": pull["changed_files"],
        "checks": [
            {
                "name": c["name"],
                "state": c.get("conclusion") or c["status"],
                "html_url": c.get("html_url"),
            }
            for c in checks.get("check_runs", [])
        ],
        "reviews": [
            {
                "author": _login(r),
                "state": r["state"],
                "body": r.get("body") or "",
                "submitted_at": r.get("submitted_at"),
            }
            for r in reviews
            if r["state"] != "PENDING"
        ],
    }


async def item_detail(token: str, repo: str, number: int) -> dict:
    path = f"/repos/{repo}/issues/{number}"
    issue, comments = await asyncio.gather(
        _call(token, "GET", path),
        _call(token, "GET", f"{path}/comments", params={"per_page": 100}),
    )
    return {
        **_item(issue, repo),
        "state": issue["state"],
        "author": _login(issue),
        "body": issue.get("body") or "",
        "labels": [label["name"] for label in issue.get("labels", [])],
        "created_at": issue["created_at"],
        "comment_count": issue.get("comments", 0),
        "comments": [
            {
                "id": c["id"],
                "author": _login(c),
                "body": c.get("body") or "",
                "created_at": c["created_at"],
            }
            for c in comments
        ],
        "pull": await _pull_details(token, repo, number) if "pull_request" in issue else None,
    }


async def comment(token: str, repo: str, number: int, body: str) -> None:
    await _call(token, "POST", f"/repos/{repo}/issues/{number}/comments", json={"body": body})


async def set_state(token: str, repo: str, number: int, state: str) -> None:
    await _call(token, "PATCH", f"/repos/{repo}/issues/{number}", json={"state": state})


async def review(token: str, repo: str, number: int, event: str, body: str, sha: str) -> None:
    await _call(
        token,
        "POST",
        f"/repos/{repo}/pulls/{number}/reviews",
        json={"event": event, "body": body, "commit_id": sha},
    )


async def merge(token: str, repo: str, number: int, method: str, sha: str) -> None:
    # The sha makes GitHub refuse if someone pushed after the user looked at it.
    await _call(
        token,
        "PUT",
        f"/repos/{repo}/pulls/{number}/merge",
        json={"merge_method": method, "sha": sha},
    )


async def pull_files(token: str, repo: str, number: int) -> dict:
    path = f"/repos/{repo}/pulls/{number}"
    files, comments = await asyncio.gather(
        _call(token, "GET", f"{path}/files", params={"per_page": 100}),
        _call(token, "GET", f"{path}/comments", params={"per_page": 100}),
    )
    return {
        "files": [
            {
                "path": f["filename"],
                "previous_path": f.get("previous_filename"),
                "status": f["status"],
                "additions": f["additions"],
                "deletions": f["deletions"],
                "patch": f.get("patch"),  # missing for binary and very large files
                "html_url": f["blob_url"],
            }
            for f in files
        ],
        "comments": [
            {
                "id": c["id"],
                "path": c["path"],
                "line": c.get("line"),  # missing once the code under it has changed
                "side": c.get("side") or "RIGHT",
                "author": _login(c),
                "body": c.get("body") or "",
                "created_at": c["created_at"],
            }
            for c in comments
        ],
    }


async def comment_on_line(
    token: str, repo: str, number: int, *, path: str, line: int, side: str, body: str, sha: str
) -> None:
    await _call(
        token,
        "POST",
        f"/repos/{repo}/pulls/{number}/comments",
        json={"path": path, "line": line, "side": side, "body": body, "commit_id": sha},
    )
