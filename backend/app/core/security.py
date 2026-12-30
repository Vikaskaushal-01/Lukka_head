import base64
import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings

_hasher = PasswordHasher()
ALGORITHM = "HS256"


class TokenError(Exception):
    pass


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(user_id: uuid.UUID) -> str:
    return _encode(user_id, "access", timedelta(minutes=settings.access_token_minutes))


def create_refresh_token(user_id: uuid.UUID, token_version: int) -> str:
    return _encode(
        user_id, "refresh", timedelta(days=settings.refresh_token_days), ver=token_version
    )


def create_oauth_state(user_id: uuid.UUID, provider: str, nonce: str) -> str:
    return _encode(user_id, "oauth", timedelta(minutes=10), provider=provider, nonce=nonce)


def create_email_token(user, kind: str) -> str:
    """kind: "reset" or "verify". Using a reset link bumps token_version, so it works once."""
    if kind == "reset":
        return _encode(user.id, kind, timedelta(minutes=30), ver=user.token_version)
    return _encode(user.id, kind, timedelta(days=3), email=user.email)


def _fernet() -> Fernet:
    secret = settings.token_encryption_key or f"token-encryption:{settings.jwt_secret}"
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str | None:
    """None if the encryption key has changed since the value was stored."""
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return None


def _encode(user_id: uuid.UUID, kind: str, ttl: timedelta, **extra) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "type": kind,
        "iat": now,
        "exp": now + ttl,
        "jti": uuid.uuid4().hex,
        **extra,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_token(token: str, expected_type: str) -> dict:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])
    except jwt.PyJWTError as exc:
        raise TokenError("invalid token") from exc
    if payload.get("type") != expected_type:
        raise TokenError("wrong token type")
    try:
        payload["sub"] = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise TokenError("invalid subject") from exc
    return payload
