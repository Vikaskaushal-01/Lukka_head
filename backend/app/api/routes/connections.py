"""Linking a user's GitHub and Discord accounts.

1. The web app calls POST /connections/{provider}/start and sends the browser to the URL.
2. The provider sends the browser back to the callback, which has no DevNex access token.
   The signed state says who started, and its nonce must match a cookie in the same browser,
   so nobody can trick someone else into completing a link.
"""

import logging
import secrets

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, SessionDep
from app.core.config import settings
from app.core.security import TokenError, create_oauth_state, decode_token
from app.models import ConnectedAccount, Provider, User
from app.schemas.integrations import AuthorizeOut, ConnectionOut
from app.services import discord, oauth
from app.services.integrations import IntegrationError

log = logging.getLogger(__name__)
router = APIRouter(prefix="/connections", tags=["connections"])

COOKIE_PATH = "/api/connections"


def _cookie(provider: Provider) -> str:
    return f"devnex_oauth_{provider}"


@router.get("", response_model=list[ConnectionOut])
async def list_connections(session: SessionDep, user: CurrentUser) -> list[ConnectionOut]:
    accounts = {
        a.provider: a
        for a in await session.scalars(
            select(ConnectedAccount).where(ConnectedAccount.user_id == user.id)
        )
    }
    return [
        ConnectionOut(
            provider=p,
            configured=oauth.is_configured(p),
            connected=p in accounts,
            username=accounts[p].username if p in accounts else None,
            avatar_url=accounts[p].avatar_url if p in accounts else None,
        )
        for p in Provider
    ]


@router.post("/{provider}/start", response_model=AuthorizeOut)
async def start(provider: Provider, user: CurrentUser, response: Response) -> AuthorizeOut:
    nonce = secrets.token_urlsafe(32)
    url = oauth.authorize_url(provider, create_oauth_state(user.id, provider, nonce))
    response.set_cookie(
        _cookie(provider),
        nonce,
        max_age=600,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
        path=COOKIE_PATH,
    )
    return AuthorizeOut(url=url)


async def _state_user(
    request: Request, session: AsyncSession, provider: Provider, state: str
) -> User | None:
    try:
        payload = decode_token(state, "oauth")
    except TokenError:
        return None
    nonce = request.cookies.get(_cookie(provider), "")
    if payload.get("provider") != provider or not secrets.compare_digest(
        nonce.encode(), str(payload.get("nonce")).encode()
    ):
        return None
    return await session.get(User, payload["sub"])


async def _link(session: AsyncSession, user: User, provider: Provider, code: str) -> str | None:
    """Returns an error code for the web app, or None on success."""
    tokens = await oauth.exchange_code(provider, code)
    identity = await oauth.fetch_identity(provider, tokens.access_token)
    account = await oauth.get_account(session, user, provider)
    if account is None:
        account = ConnectedAccount(user_id=user.id, provider=provider)
    account.provider_user_id = identity.id
    account.username = identity.username
    account.avatar_url = identity.avatar_url
    oauth.store_tokens(account, tokens)
    session.add(account)
    if provider == Provider.GITHUB and not user.github_username:
        user.github_username = identity.username
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        return "already_linked"
    return None


@router.get("/{provider}/callback", include_in_schema=False)
async def callback(
    provider: Provider,
    request: Request,
    session: SessionDep,
    code: str = "",
    state: str = "",
    error: str = "",
) -> RedirectResponse:
    user = await _state_user(request, session, provider, state)
    if user is None:
        problem: str | None = "invalid_state"
    elif error or not code:
        problem = "denied"
    else:
        try:
            problem = await _link(session, user, provider, code)
        except IntegrationError as exc:
            log.warning("Linking %s failed: %s", provider, exc)
            problem = "failed"
    query = f"connect_error={problem}" if problem else f"connected={provider}"
    redirect = RedirectResponse(
        f"{settings.public_url}/?{query}", status_code=status.HTTP_303_SEE_OTHER
    )
    redirect.delete_cookie(_cookie(provider), path=COOKIE_PATH)
    return redirect


@router.delete("/{provider}", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect(provider: Provider, session: SessionDep, user: CurrentUser) -> None:
    account = await oauth.get_account(session, user, provider)
    if account is None:
        return
    await session.delete(account)
    await session.commit()
    if provider == Provider.DISCORD:
        discord.forget_user(account)
    await oauth.revoke(account)
