from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import SessionDep
from app.api.routes import auth, communities, messages, repositories, users

api_router = APIRouter(prefix="/api")
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(communities.router)
api_router.include_router(repositories.router)
api_router.include_router(messages.router)


@api_router.get("/health", tags=["meta"])
async def health(session: SessionDep) -> dict[str, str]:
    await session.execute(text("SELECT 1"))
    return {"status": "ok"}
