from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Query, UploadFile, status
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep, not_found
from app.core import ratelimit
from app.models import ConnectedAccount, DiscordPost, Provider
from app.schemas.integrations import (
    DiscordChannelOut,
    DiscordEventOut,
    DiscordGuildOut,
    DiscordMessageCreate,
    DiscordMessageEdit,
    DiscordMessageOut,
    DiscordPollCreate,
)
from app.services import discord, files, oauth

router = APIRouter(prefix="/discord", tags=["discord"])


async def _account(session: SessionDep, user: CurrentUser) -> ConnectedAccount:
    return await oauth.require_account(session, user, Provider.DISCORD)


Account = Annotated[ConnectedAccount, Depends(_account)]
Snowflake = Annotated[str, Path(pattern=r"^[0-9]{15,20}$")]


@router.get("/guilds", response_model=list[DiscordGuildOut])
async def guilds(session: SessionDep, account: Account) -> list[dict]:
    return await discord.list_guilds(account, await oauth.access_token(session, account))


@router.get("/guilds/{guild_id}/channels", response_model=list[DiscordChannelOut])
async def channels(guild_id: Snowflake, account: Account) -> list[dict]:
    return await discord.list_channels(account, guild_id)


@router.get("/guilds/{guild_id}/events", response_model=list[DiscordEventOut])
async def events(guild_id: Snowflake, account: Account) -> list[dict]:
    return await discord.list_events(account, guild_id)


MESSAGES = "/guilds/{guild_id}/channels/{channel_id}/messages"


async def _limit(user: CurrentUser) -> None:
    await ratelimit.hit(f"discord-send:{user.id}", 20, 60)


@router.get(MESSAGES, response_model=list[DiscordMessageOut])
async def messages(
    guild_id: Snowflake,
    channel_id: Snowflake,
    account: Account,
    session: SessionDep,
    before: Annotated[str | None, Query(pattern=r"^[0-9]{15,20}$")] = None,
) -> list[dict]:
    found = await discord.list_messages(account, guild_id, channel_id, before)
    mine = set(
        await session.scalars(
            select(DiscordPost.message_id).where(
                DiscordPost.user_id == account.user_id,
                DiscordPost.message_id.in_([m["id"] for m in found]),
            )
        )
    )
    # `found` is shared through a cache, so build new dicts for this user.
    return [_for_sender(m) if m["id"] in mine else m for m in found]


def _for_sender(message: dict) -> dict:
    return {**message, "my_text": discord.own_text(message["raw"])}


async def _remember(session: SessionDep, account: ConnectedAccount, sent: dict, channel: str):
    session.add(DiscordPost(message_id=sent["id"], channel_id=channel, user_id=account.user_id))
    await session.commit()
    return _for_sender(sent)


def _not_blank(text: str) -> str:
    text = text.strip()
    if not text:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Message is empty")
    return text


@router.post(
    MESSAGES,
    response_model=DiscordMessageOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_limit)],
)
async def send(
    guild_id: Snowflake,
    channel_id: Snowflake,
    body: DiscordMessageCreate,
    account: Account,
    session: SessionDep,
) -> dict:
    sent = await discord.send_message(
        account, guild_id, channel_id, _not_blank(body.content), body.reply_to
    )
    return await _remember(session, account, sent, channel_id)


@router.post(
    "/guilds/{guild_id}/channels/{channel_id}/files",
    response_model=DiscordMessageOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_limit)],
)
async def send_files(
    guild_id: Snowflake,
    channel_id: Snowflake,
    account: Account,
    session: SessionDep,
    uploads: Annotated[list[UploadFile], File(alias="files", max_length=files.MAX_FILES)],
    content: Annotated[str, Form(max_length=1900)] = "",
    reply_to: Annotated[str | None, Form(pattern=r"^[0-9]{15,20}$")] = None,
) -> dict:
    """Passed straight on to Discord; DevNex keeps no copy."""
    attached = [(files.clean_name(f.filename), await files.read(f)) for f in uploads]
    sent = await discord.send_message(
        account, guild_id, channel_id, content.strip(), reply_to, attached
    )
    return await _remember(session, account, sent, channel_id)


@router.post(
    "/guilds/{guild_id}/channels/{channel_id}/polls",
    response_model=DiscordMessageOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_limit)],
)
async def create_poll(
    guild_id: Snowflake,
    channel_id: Snowflake,
    body: DiscordPollCreate,
    account: Account,
    session: SessionDep,
) -> dict:
    sent = await discord.create_poll(
        account, guild_id, channel_id, body.question, body.answers, body.hours, body.multiselect
    )
    return await _remember(session, account, sent, channel_id)


async def _own_post(
    session: SessionDep, account: ConnectedAccount, channel_id: str, message_id: str
) -> DiscordPost:
    post = await session.get(DiscordPost, message_id)
    if post is None or post.user_id != account.user_id or post.channel_id != channel_id:
        raise not_found("Message")
    return post


@router.patch(
    MESSAGES + "/{message_id}",
    response_model=DiscordMessageOut,
    dependencies=[Depends(_limit)],
)
async def edit(
    guild_id: Snowflake,
    channel_id: Snowflake,
    message_id: Snowflake,
    body: DiscordMessageEdit,
    account: Account,
    session: SessionDep,
) -> dict:
    await _own_post(session, account, channel_id, message_id)
    return _for_sender(
        await discord.edit_message(
            account, guild_id, channel_id, message_id, _not_blank(body.content)
        )
    )


@router.delete(MESSAGES + "/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(
    guild_id: Snowflake,
    channel_id: Snowflake,
    message_id: Snowflake,
    account: Account,
    session: SessionDep,
) -> None:
    post = await _own_post(session, account, channel_id, message_id)
    await discord.delete_message(account, guild_id, channel_id, message_id)
    await session.delete(post)
    await session.commit()
