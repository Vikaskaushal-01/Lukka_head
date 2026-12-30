from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import SessionDep
from app.api.routes import (
    auth,
    communities,
    connections,
    direct,
    discord,
    github,
    invites,
    messages,
    notifications,
    repositories,
    uploads,
    users,
)

api_router = APIRouter(prefix="/api")
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(communities.router)
api_router.include_router(invites.router)
api_router.include_router(repositories.router)
api_router.include_router(messages.router)
api_router.include_router(uploads.router)
api_router.include_router(direct.router)
api_router.include_router(notifications.router)
api_router.include_router(connections.router)
api_router.include_router(github.router)
api_router.include_router(discord.router)


@api_router.get("/health", tags=["meta"])
async def health(session: SessionDep) -> dict[str, str]:
    await session.execute(text("SELECT 1"))
    return {"status": "ok"}
