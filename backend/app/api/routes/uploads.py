import uuid
from datetime import timedelta
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response, UploadFile, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import undefer

from app.api.deps import CurrentUser, SessionDep, not_found
from app.core import ratelimit
from app.models import Upload
from app.models.base import utcnow
from app.schemas.message import AttachmentOut
from app.services import files

router = APIRouter(prefix="/uploads", tags=["uploads"])

QUOTA = 200 * 1024 * 1024  # per user


@router.post("", response_model=AttachmentOut, status_code=status.HTTP_201_CREATED)
async def upload(file: UploadFile, session: SessionDep, user: CurrentUser) -> Upload:
    """Upload first, then send a message with the returned id."""
    await ratelimit.hit(f"upload:{user.id}", 30, 300)
    data = await files.read(file)
    # Clear out files this user picked but never sent.
    await session.execute(
        delete(Upload).where(
            Upload.owner_id == user.id,
            Upload.message_id.is_(None),
            Upload.created_at < utcnow() - timedelta(days=1),
        )
    )
    used = await session.scalar(select(func.sum(Upload.size)).where(Upload.owner_id == user.id))
    if (used or 0) + len(data) > QUOTA:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            "Your 200 MB of file space is full. Delete some messages with files first",
        )
    item = Upload(
        owner_id=user.id,
        filename=files.clean_name(file.filename),
        content_type=files.sniff(data),
        size=len(data),
        data=data,
    )
    session.add(item)
    await session.commit()
    return item


@router.get("/{upload_id}", include_in_schema=False)
async def download(upload_id: uuid.UUID, expires: int, sig: str, session: SessionDep) -> Response:
    if not files.check_signature(upload_id, expires, sig):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This link has expired")
    item = await session.get(Upload, upload_id, options=[undefer(Upload.data)])
    if item is None:
        raise not_found("File")
    how = "inline" if item.content_type.startswith("image/") else "attachment"
    return Response(
        item.data,
        media_type=item.content_type,
        headers={
            "Content-Disposition": f"{how}; filename*=UTF-8''{quote(item.filename, safe='')}",
            "Cache-Control": "private, max-age=86400, immutable",
        },
    )
