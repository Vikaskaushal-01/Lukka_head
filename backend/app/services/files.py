import hashlib
import hmac
import re
import time
import uuid

from fastapi import HTTPException, UploadFile, status

from app.core.config import settings

MAX_FILE = 8 * 1024 * 1024
MAX_FILES = 5
LINK_SECONDS = 7 * 86400

_IMAGES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)


def sniff(data: bytes) -> str:
    """Only what we recognise ourselves is shown inline. Everything else is a plain download."""
    for magic, kind in _IMAGES:
        if data.startswith(magic):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


def clean_name(name: str | None) -> str:
    name = re.sub(r'[\x00-\x1f\x7f"\\/]', "_", (name or "").strip())
    return name[-200:] or "file"


async def read(file: UploadFile) -> bytes:
    data = await file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Files can be up to 8 MB")
    if not data:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "That file is empty")
    return data


def _signature(upload_id: uuid.UUID, expires: int) -> str:
    message = f"upload:{upload_id}:{expires}".encode()
    return hmac.new(settings.jwt_secret.encode(), message, hashlib.sha256).hexdigest()


def signed_url(upload_id: uuid.UUID) -> str:
    """<img> can't send a login, so the link itself carries the permission for a while."""
    # Rounded to the day, so the browser can cache the file under a stable address.
    expires = (int(time.time()) // 86400 + 1) * 86400 + LINK_SECONDS
    return f"/api/uploads/{upload_id}?expires={expires}&sig={_signature(upload_id, expires)}"


def check_signature(upload_id: uuid.UUID, expires: int, sig: str) -> bool:
    good = hmac.compare_digest(sig.encode(), _signature(upload_id, expires).encode())
    return good and expires > time.time()
