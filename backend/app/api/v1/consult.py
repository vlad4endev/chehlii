"""Внутренний API консультаций: бот кладёт сообщения клиента."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.enums import Channel, ConsultSender, ConsultStatus
from app.models.client import Client
from app.models.consult import ConsultThread
from app.services import consult, media, media_assets, yandex_disk

router = APIRouter()
Session = Annotated[AsyncSession, Depends(get_session)]


class MediaItem(BaseModel):
    url: str
    type: str = "image"
    name: str | None = None


class ConsultIn(BaseModel):
    client_id: int
    text: str | None = Field(default=None, max_length=4000)
    media: list[MediaItem] = Field(default_factory=list, max_length=10)


class ConsultOut(BaseModel):
    thread_id: int
    message_id: int
    created_at: datetime


@router.post("/files")
async def upload_consult_file(file: UploadFile, session: Session) -> dict[str, str]:
    """Сохранить вложение клиента (фото, видео, голосовое, файл) + реестр + архив."""
    data = await file.read()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Пустой файл.")
    ext, kind = media.consult_kind(file.content_type, file.filename, data)
    limit = media.MAX_VIDEO_BYTES if kind in ("video", "audio") else media.MAX_BYTES
    if len(data) > limit:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"Файл больше {limit // (1024 * 1024)} МБ.",
        )
    name = media.named(file.filename, ext, "consult")
    root = await media_assets.disk_root(session)
    remote = yandex_disk.consult_path(root, name)
    saved, _asset, disk_url = await media_assets.persist(
        session,
        data,
        ext=ext,
        subdir="consult",
        kind=kind,
        owner_type="consult",
        original_filename=file.filename,
        disk_remote_path=remote,
        require_disk=False,
    )
    await session.commit()
    out: dict[str, str] = {
        "url": saved.url,
        "type": kind,
        "name": name,
        "sha256": saved.sha256,
    }
    if disk_url:
        out["disk_url"] = disk_url
    return out


@router.post("/messages", response_model=ConsultOut)
async def post_client_message(body: ConsultIn, session: Session) -> ConsultOut:
    client = await session.get(Client, body.client_id)
    if client is None or client.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Клиент не найден")
    text = (body.text or "").strip() or None
    items = [m.model_dump() for m in body.media if m.url]
    if not text and not items:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Пустое сообщение")
    thread = await consult.get_or_create_thread(session, client.id)
    msg = await consult.add_message(
        session,
        thread=thread,
        sender=ConsultSender.CLIENT,
        text=text,
        media=items,
    )
    await session.commit()
    return ConsultOut(thread_id=thread.id, message_id=msg.id, created_at=msg.created_at)


@router.get("/open/{client_id}")
async def has_open_thread(client_id: int, session: Session) -> dict:
    """Есть ли открытый диалог — бот решает, слать свободный текст в консультацию."""
    row = await session.scalar(
        select(ConsultThread).where(
            ConsultThread.client_id == client_id,
            ConsultThread.status == ConsultStatus.OPEN,
        )
    )
    return {"open": row is not None, "thread_id": row.id if row else None}


class PendingTakeIn(BaseModel):
    client_id: int | None = None
    channel: str | None = Field(default=None, max_length=8)
    channel_user_id: str | None = Field(default=None, max_length=64)


@router.post("/pending/take")
async def take_pending(body: PendingTakeIn, session: Session) -> dict:
    """Снять pending_fsm: бот применяет FSM до выбора хендлера (outer middleware)."""
    client_id = body.client_id
    if client_id is None:
        if not body.channel or not body.channel_user_id:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "Нужен client_id или channel + channel_user_id"
            )
        try:
            channel = Channel(body.channel)
        except ValueError as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Неизвестный канал") from e
        client = await session.scalar(
            select(Client).where(
                Client.channel == channel,
                Client.channel_user_id == body.channel_user_id,
            )
        )
        if client is None:
            return {"pending": None}
        client_id = client.id
    pending = await consult.take_pending_fsm(session, client_id=client_id)
    await session.commit()
    return {"pending": pending}
