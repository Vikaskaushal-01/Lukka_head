from fastapi import APIRouter, BackgroundTasks, Cookie, HTTPException, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, SessionDep
from app.api.routes.users import build_me
from app.core import ratelimit
from app.core.config import settings
from app.core.security import (
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models import Community, User
from app.models.base import utcnow
from app.schemas.user import (
    AccountDelete,
    AuthOut,
    ForgotPassword,
    LoginIn,
    PasswordChange,
    RegisterIn,
    ResetPassword,
    VerifyEmail,
)
from app.services import email, oauth
from app.services.accounts import delete_account, delete_community

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "devnex_refresh"
# A real hash so failed lookups cost the same as failed passwords (no user enumeration by timing).
_DUMMY_HASH = hash_password("timing-equalizer")


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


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
    return AuthOut(
        access_token=create_access_token(user.id),
        user=await build_me(session, user),
    )


@router.post("/register", response_model=AuthOut, status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterIn,
    session: SessionDep,
    request: Request,
    response: Response,
    background: BackgroundTasks,
) -> AuthOut:
    await ratelimit.hit(f"register:{_ip(request)}", 20, 3600)
    address = body.email.lower()
    taken = await session.scalar(
        select(func.count())
        .select_from(User)
        .where(or_(User.username == body.username, User.email == address))
    )
    if taken:
        raise HTTPException(status.HTTP_409_CONFLICT, "Username or email already in use")
    user = User(
        username=body.username,
        email=address,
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
    background.add_task(email.send_verification, user)
    return await _auth_response(session, response, user)


@router.post("/login", response_model=AuthOut)
async def login(
    body: LoginIn, session: SessionDep, request: Request, response: Response
) -> AuthOut:
    ident = body.login.strip().lower()
    await ratelimit.hit(f"login:{_ip(request)}", 60, 300)
    # Per account too, because attackers can switch addresses. Only failures count.
    failures = f"login-failed:{ident}", 20, 900
    await ratelimit.check(*failures)
    user = await session.scalar(
        select(User).where(or_(User.username == ident, User.email == ident))
    )
    if user is None:
        verify_password(_DUMMY_HASH, body.password)
        await ratelimit.hit(*failures)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    if not verify_password(user.password_hash, body.password):
        await ratelimit.hit(*failures)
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


async def _confirm_password(user: User, password: str) -> None:
    await ratelimit.hit(f"confirm:{user.id}", 10, 900)
    if not verify_password(user.password_hash, password):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That password is not correct")


@router.post("/password", response_model=AuthOut)
async def change_password(
    body: PasswordChange, user: CurrentUser, session: SessionDep, response: Response
) -> AuthOut:
    """Also signs out every other device."""
    await _confirm_password(user, body.current_password)
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1
    await session.commit()
    return await _auth_response(session, response, user)


@router.post("/delete-account", status_code=status.HTTP_204_NO_CONTENT)
async def remove_account(
    body: AccountDelete, user: CurrentUser, session: SessionDep, response: Response
) -> None:
    await _confirm_password(user, body.password)
    owned = list(await session.scalars(select(Community).where(Community.owner_id == user.id)))
    shared = [c.name for c in owned if c.member_count > 1]
    if shared:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Transfer or delete the communities you own first: {', '.join(shared)}",
        )
    for community in owned:  # nobody else is in these
        await delete_community(session, community)
    accounts = await delete_account(session, user)
    await session.commit()
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")
    for account in accounts:
        await oauth.revoke(account)


@router.post("/forgot", status_code=status.HTTP_204_NO_CONTENT)
async def forgot_password(
    body: ForgotPassword, session: SessionDep, request: Request, background: BackgroundTasks
) -> None:
    """Always answers the same, so it can't be used to find out who has an account."""
    if not email.available():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Password reset is not set up on this server yet"
        )
    address = body.email.lower()
    await ratelimit.hit(f"forgot:{_ip(request)}", 20, 3600)
    await ratelimit.hit(f"forgot:{address}", 3, 3600)
    user = await session.scalar(select(User).where(User.email == address))
    if user is not None and not user.is_deleted:
        background.add_task(email.send_password_reset, user)


@router.post("/reset", response_model=AuthOut)
async def reset_password(
    body: ResetPassword, session: SessionDep, request: Request, response: Response
) -> AuthOut:
    """Signs in here and signs out every other device."""
    await ratelimit.hit(f"reset:{_ip(request)}", 30, 3600)
    invalid = HTTPException(
        status.HTTP_400_BAD_REQUEST, "This link has expired or was already used. Ask for a new one"
    )
    try:
        payload = decode_token(body.token, "reset")
    except TokenError:
        raise invalid
    user = await session.get(User, payload["sub"], with_for_update=True)
    if user is None or user.is_deleted or payload.get("ver") != user.token_version:
        raise invalid
    user.password_hash = hash_password(body.password)
    user.token_version += 1
    user.email_verified_at = user.email_verified_at or utcnow()  # the link reached them
    await session.commit()
    return await _auth_response(session, response, user)


@router.post("/verify", status_code=status.HTTP_204_NO_CONTENT)
async def verify_email(body: VerifyEmail, session: SessionDep) -> None:
    invalid = HTTPException(status.HTTP_400_BAD_REQUEST, "This link has expired. Ask for a new one")
    try:
        payload = decode_token(body.token, "verify")
    except TokenError:
        raise invalid
    user = await session.get(User, payload["sub"])
    if user is None or payload.get("email") != user.email:
        raise invalid
    user.email_verified_at = user.email_verified_at or utcnow()
    await session.commit()


@router.post("/verify/resend", status_code=status.HTTP_204_NO_CONTENT)
async def resend_verification(user: CurrentUser, background: BackgroundTasks) -> None:
    if not email.available():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Email is not set up on this server yet"
        )
    await ratelimit.hit(f"verify:{user.id}", 3, 3600)
    if user.email_verified_at is None:
        background.add_task(email.send_verification, user)
