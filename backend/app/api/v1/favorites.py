"""Избранное мини-приложения: серверное, отдельно для Telegram и MAX."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.enums import Channel
from app.models.catalog import CaseType
from app.models.client import Client
from app.models.engagement import Favorite
from app.services import promo

router = APIRouter()
Session = Annotated[AsyncSession, Depends(get_session)]

_PUBLIC_CHANNELS = {Channel.TG, Channel.MAX}


class FavoritesOut(BaseModel):
    case_type_ids: list[int]


class FavoriteToggleIn(BaseModel):
    channel: Channel
    channel_user_id: str = Field(min_length=1, max_length=64)
    case_type_id: int


class FavoriteToggleOut(FavoritesOut):
    favorite: bool


def _check_channel(channel: Channel) -> None:
    if channel not in _PUBLIC_CHANNELS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Избранное есть только в Telegram и MAX")


async def _client(
    session: AsyncSession, channel: Channel, channel_user_id: str, *, create: bool
) -> Client | None:
    client = await session.scalar(
        select(Client).where(
            Client.channel == channel,
            Client.channel_user_id == channel_user_id,
        )
    )
    if client is not None:
        if client.deleted_at is not None and create:
            client.deleted_at = None
        return client
    if not create:
        return None
    client = Client(
        channel=channel,
        channel_user_id=channel_user_id,
        date_start=datetime.now(UTC),
        slave_code="CHL" + secrets.token_hex(3).upper(),
    )
    session.add(client)
    await session.flush()
    await promo.apply_defaults(session, client)
    return client


async def _ids(session: AsyncSession, client_id: int) -> list[int]:
    rows = await session.scalars(
        select(Favorite.case_type_id)
        .where(Favorite.client_id == client_id)
        .order_by(Favorite.created_at.desc())
    )
    return list(rows.all())


@router.get("", response_model=FavoritesOut)
async def list_favorites(
    session: Session,
    channel: Channel,
    channel_user_id: Annotated[str, Query(min_length=1, max_length=64)],
) -> FavoritesOut:
    _check_channel(channel)
    client = await _client(session, channel, channel_user_id, create=False)
    if client is None or client.deleted_at is not None:
        return FavoritesOut(case_type_ids=[])
    return FavoritesOut(case_type_ids=await _ids(session, client.id))


@router.post("", response_model=FavoriteToggleOut)
async def toggle_favorite(payload: FavoriteToggleIn, session: Session) -> FavoriteToggleOut:
    _check_channel(payload.channel)
    case = await session.get(CaseType, payload.case_type_id)
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Чехол не найден")
    client = await _client(session, payload.channel, payload.channel_user_id, create=True)
    assert client is not None
    existing = await session.scalar(
        select(Favorite).where(
            Favorite.client_id == client.id,
            Favorite.case_type_id == payload.case_type_id,
        )
    )
    favorite = existing is None
    if existing is None:
        session.add(
            Favorite(
                client_id=client.id,
                case_type_id=payload.case_type_id,
                created_at=datetime.now(UTC),
            )
        )
    else:
        await session.delete(existing)
    await session.commit()
    return FavoriteToggleOut(case_type_ids=await _ids(session, client.id), favorite=favorite)
