"""OAuth for linking GitHub and Discord accounts, and the tokens that come out of it."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decrypt_secret, encrypt_secret
from app.models import ConnectedAccount, Provider, User
from app.services.integrations import IntegrationError, request

log = logging.getLogger(__name__)

LABEL = {Provider.GITHUB: "GitHub", Provider.DISCORD: "Discord"}
_AUTHORIZE_URL = {
    Provider.GITHUB: "https://github.com/login/oauth/authorize",
    Provider.DISCORD: "https://discord.com/oauth2/authorize",
}
_TOKEN_URL = {
    Provider.GITHUB: "https://github.com/login/oauth/access_token",
    Provider.DISCORD: "https://discord.com/api/oauth2/token",
}
_ME_URL = {
    Provider.GITHUB: "https://api.github.com/user",
    Provider.DISCORD: "https://discord.com/api/v10/users/@me",
}


@dataclass
class TokenSet:
    access_token: str
    refresh_token: str | None
    expires_at: datetime | None


@dataclass
class Identity:
    id: str
    username: str
    avatar_url: str | None


def _credentials(provider: Provider) -> tuple[str, str] | None:
    if provider == Provider.GITHUB:
        pair = settings.github_client_id, settings.github_client_secret
    else:
        pair = settings.discord_client_id, settings.discord_client_secret
    return (pair[0], pair[1]) if pair[0] and pair[1] else None


def is_configured(provider: Provider) -> bool:
    return _credentials(provider) is not None


def _require_credentials(provider: Provider) -> tuple[str, str]:
    creds = _credentials(provider)
    if creds is None:
        raise IntegrationError(f"{LABEL[provider]} is not set up on this server yet", 503)
    return creds


def redirect_uri(provider: Provider) -> str:
    return f"{settings.public_url}/api/connections/{provider}/callback"


def authorize_url(provider: Provider, state: str) -> str:
    client_id, _ = _require_credentials(provider)
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri(provider),
        "response_type": "code",
        "scope": settings.github_scopes if provider == Provider.GITHUB else "identify guilds",
        "state": state,
    }
    return f"{_AUTHORIZE_URL[provider]}?{urlencode(params)}"


async def _token_request(provider: Provider, data: dict[str, str]) -> TokenSet | None:
    """None if the provider rejected the grant."""
    client_id, client_secret = _require_credentials(provider)
    resp = await request(
        LABEL[provider],
        "POST",
        _TOKEN_URL[provider],
        data={**data, "client_id": client_id, "client_secret": client_secret},
        headers={"Accept": "application/json", "User-Agent": "DevNex"},
    )
    if resp.status_code == 429 or resp.status_code >= 500:
        raise IntegrationError(f"{LABEL[provider]} is unavailable, try again shortly")
    body = resp.json() if resp.status_code == 200 else {}
    if "access_token" not in body:  # GitHub reports errors with a 200
        log.warning("%s rejected a token request (HTTP %s)", provider, resp.status_code)
        return None
    expires_in = body.get("expires_in")
    return TokenSet(
        access_token=body["access_token"],
        refresh_token=body.get("refresh_token"),
        expires_at=datetime.now(UTC) + timedelta(seconds=int(expires_in)) if expires_in else None,
    )


async def exchange_code(provider: Provider, code: str) -> TokenSet:
    tokens = await _token_request(
        provider,
        {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(provider)},
    )
    if tokens is None:
        raise IntegrationError(f"{LABEL[provider]} rejected the sign-in", 400)
    return tokens


async def fetch_identity(provider: Provider, access_token: str) -> Identity:
    resp = await request(
        LABEL[provider],
        "GET",
        _ME_URL[provider],
        headers={"Authorization": f"Bearer {access_token}", "User-Agent": "DevNex"},
    )
    if resp.status_code != 200:
        raise IntegrationError(f"Could not read your {LABEL[provider]} account")
    me = resp.json()
    if provider == Provider.GITHUB:
        return Identity(str(me["id"]), me["login"], me.get("avatar_url"))
    avatar = me.get("avatar")
    return Identity(
        me["id"],
        me["username"],
        f"https://cdn.discordapp.com/avatars/{me['id']}/{avatar}.png?size=128" if avatar else None,
    )


def store_tokens(account: ConnectedAccount, tokens: TokenSet) -> None:
    account.access_token_enc = encrypt_secret(tokens.access_token)
    account.refresh_token_enc = (
        encrypt_secret(tokens.refresh_token) if tokens.refresh_token else None
    )
    account.expires_at = tokens.expires_at


async def get_account(
    session: AsyncSession, user: User, provider: Provider
) -> ConnectedAccount | None:
    return await session.scalar(
        select(ConnectedAccount).where(
            ConnectedAccount.user_id == user.id, ConnectedAccount.provider == provider
        )
    )


async def require_account(
    session: AsyncSession, user: User, provider: Provider
) -> ConnectedAccount:
    account = await get_account(session, user, provider)
    if account is None:
        raise IntegrationError(f"Connect your {LABEL[provider]} account first", 409)
    return account


def reconnect_error(provider: Provider) -> IntegrationError:
    return IntegrationError(f"{LABEL[provider]} access has expired, reconnect your account", 409)


def _expiring(account: ConnectedAccount) -> bool:
    if account.expires_at is None:
        return False
    expires = account.expires_at
    if expires.tzinfo is None:  # SQLite drops the timezone
        expires = expires.replace(tzinfo=UTC)
    return expires < datetime.now(UTC) + timedelta(minutes=1)


async def access_token(session: AsyncSession, account: ConnectedAccount) -> str:
    """A usable access token, refreshed first if it is about to expire."""
    if _expiring(account):
        # Refresh tokens are single use. Lock the row so parallel requests don't both spend it.
        await session.refresh(account, with_for_update=True)
        if _expiring(account):
            refresh = account.refresh_token_enc and decrypt_secret(account.refresh_token_enc)
            tokens = (
                await _token_request(
                    account.provider, {"grant_type": "refresh_token", "refresh_token": refresh}
                )
                if refresh
                else None
            )
            if tokens is None:
                raise reconnect_error(account.provider)
            store_tokens(account, tokens)
        await session.commit()
    token = decrypt_secret(account.access_token_enc)
    if token is None:
        raise reconnect_error(account.provider)
    return token


async def revoke(account: ConnectedAccount) -> None:
    """Best effort: disconnecting must work even if the provider is down."""
    creds = _credentials(account.provider)
    token = decrypt_secret(account.access_token_enc)
    if creds is None or token is None:
        return
    try:
        if account.provider == Provider.GITHUB:
            resp = await request(
                "GitHub",
                "DELETE",
                f"https://api.github.com/applications/{creds[0]}/token",
                auth=creds,
                json={"access_token": token},
                headers={"Accept": "application/vnd.github+json", "User-Agent": "DevNex"},
            )
        else:
            resp = await request(
                "Discord",
                "POST",
                "https://discord.com/api/oauth2/token/revoke",
                auth=creds,
                data={"token": token, "token_type_hint": "access_token"},
            )
        if resp.status_code >= 400:
            log.warning("Could not revoke %s token: HTTP %s", account.provider, resp.status_code)
    except IntegrationError as exc:
        log.warning("Could not revoke %s token: %s", account.provider, exc)
