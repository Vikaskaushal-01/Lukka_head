from dataclasses import dataclass

import httpx

from app.core.config import settings

API = "https://api.github.com"


class GitHubError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class GitHubRepo:
    full_name: str
    name: str
    description: str
    html_url: str
    default_branch: str
    language: str | None
    stars: int
    private: bool


def _headers(accept: str = "application/vnd.github+json") -> dict[str, str]:
    headers = {"Accept": accept, "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "DevNex"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    return headers


async def fetch_repo(full_name: str) -> GitHubRepo:
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(f"{API}/repos/{full_name}", headers=_headers())
    if resp.status_code == 404:
        raise GitHubError("GitHub repository not found (or it is private)", 404)
    if resp.status_code == 403:
        raise GitHubError("GitHub rate limit reached, try again later", 429)
    if resp.status_code != 200:
        raise GitHubError(f"GitHub returned {resp.status_code}")
    d = resp.json()
    return GitHubRepo(
        full_name=d["full_name"],
        name=d["name"],
        description=d.get("description") or "",
        html_url=d["html_url"],
        default_branch=d.get("default_branch") or "main",
        language=d.get("language"),
        stars=d.get("stargazers_count", 0),
        private=d.get("private", False),
    )


async def fetch_readme(full_name: str) -> str | None:
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            f"{API}/repos/{full_name}/readme", headers=_headers("application/vnd.github.raw+json")
        )
    if resp.status_code == 404:
        return None
    if resp.status_code != 200:
        raise GitHubError(f"GitHub returned {resp.status_code}")
    return resp.text
