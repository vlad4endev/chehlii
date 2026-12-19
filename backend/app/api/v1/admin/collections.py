"""Коллекции готовых дизайнов (AdminUI, только Админ): лента «Коллекции» в каталоге."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.admin.deps import AdminOnly
from app.core.database import get_session
from app.models.catalog import CaseType, Collection

router = APIRouter()

Session = Annotated[AsyncSession, Depends(get_session)]


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    cover_url: str | None = Field(default=None, max_length=1024)
    sort_order: int = 0
    is_active: bool = True


class CollectionOut(BaseModel):
    id: int
    name: str
    cover_url: str | None
    sort_order: int
    is_active: bool
    designs_count: int


async def _out(session: AsyncSession, c: Collection) -> CollectionOut:
    count = await session.scalar(
        select(func.count(CaseType.id)).where(CaseType.collection_id == c.id)
    )
    return CollectionOut(
        id=c.id,
        name=c.name,
        cover_url=c.cover_url,
        sort_order=c.sort_order,
        is_active=c.is_active,
        designs_count=count or 0,
    )


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as e:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Коллекция с таким названием уже есть") from e


async def _get_or_404(session: AsyncSession, collection_id: int) -> Collection:
    c = await session.get(Collection, collection_id)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Коллекция не найдена")
    return c


@router.get("", response_model=list[CollectionOut])
async def list_collections(_: AdminOnly, session: Session) -> list[CollectionOut]:
    rows = await session.execute(select(Collection).order_by(Collection.sort_order, Collection.id))
    return [await _out(session, c) for c in rows.scalars().all()]


@router.post("", response_model=CollectionOut, status_code=status.HTTP_201_CREATED)
async def create_collection(body: CollectionIn, _: AdminOnly, session: Session) -> CollectionOut:
    c = Collection(**body.model_dump())
    c.name = c.name.strip()
    session.add(c)
    await _commit(session)
    await session.refresh(c)
    return await _out(session, c)


@router.patch("/{collection_id}", response_model=CollectionOut)
async def update_collection(
    collection_id: int, body: CollectionIn, _: AdminOnly, session: Session
) -> CollectionOut:
    c = await _get_or_404(session, collection_id)
    for field, value in body.model_dump().items():
        setattr(c, field, value)
    c.name = c.name.strip()
    await _commit(session)
    await session.refresh(c)
    return await _out(session, c)


@router.delete("/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_collection(collection_id: int, _: AdminOnly, session: Session) -> None:
    """Удаление не трогает дизайны: они остаются в каталоге без коллекции (FK SET NULL)."""
    c = await _get_or_404(session, collection_id)
    await session.delete(c)
    await session.commit()
