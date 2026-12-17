from fastapi import APIRouter, Cookie, HTTPException, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, SessionDep
from app.api.routes.users import build_profile
from app.core.config import settings
from app.core.security import (
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models import User
from app.schemas.user import AuthOut, LoginIn, RegisterIn, UserMe

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "devnex_refresh"
# A real hash so failed lookups cost the same as failed passwords (no user enumeration by timing).
_DUMMY_HASH = hash_password("timing-equalizer")


def _set_refresh_cookie(response: Response, user: User) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        create_refresh_token(user.id, user.token_version),
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
        path="/api/auth",
    )


async def _auth_response(session: SessionDep, response: Response, user: User) -> AuthOut:
    _set_refresh_cookie(response, user)
    profile = await build_profile(session, user, viewer=user)
    return AuthOut(
        access_token=create_access_token(user.id),
        user=UserMe(**profile.model_dump(), email=user.email),
    )


@router.post("/register", response_model=AuthOut, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterIn, session: SessionDep, response: Response) -> AuthOut:
    email = body.email.lower()
    taken = await session.scalar(
        select(func.count())
        .select_from(User)
        .where(or_(User.username == body.username, User.email == email))
    )
    if taken:
        raise HTTPException(status.HTTP_409_CONFLICT, "Username or email already in use")
    user = User(
        username=body.username,
        email=email,
        display_name=body.display_name or body.username,
        password_hash=hash_password(body.password),
        bio="",
        skills=[],
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Username or email already in use")
    return await _auth_response(session, response, user)


@router.post("/login", response_model=AuthOut)
async def login(body: LoginIn, session: SessionDep, response: Response) -> AuthOut:
    ident = body.login.strip().lower()
    user = await session.scalar(
        select(User).where(or_(User.username == ident, User.email == ident))
    )
    if user is None:
        verify_password(_DUMMY_HASH, body.password)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    if not verify_password(user.password_hash, body.password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    return await _auth_response(session, response, user)


@router.post("/refresh", response_model=AuthOut)
async def refresh(
    session: SessionDep,
    response: Response,
    devnex_refresh: str | None = Cookie(default=None),
) -> AuthOut:
    if not devnex_refresh:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No session")
    try:
        payload = decode_token(devnex_refresh, "refresh")
    except TokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired")
    user = await session.get(User, payload["sub"])
    if user is None or payload.get("ver") != user.token_version:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session revoked")
    return await _auth_response(session, response, user)  # rotates the refresh cookie


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(user: CurrentUser, session: SessionDep, response: Response) -> None:
    user.token_version += 1
    await session.commit()
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")
