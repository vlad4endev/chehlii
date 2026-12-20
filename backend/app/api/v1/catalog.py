"""Каталог типов чехлов (чтение). Общий источник данных для мини-приложения и лендинга.

Финансовые поля (cost/margin) не отдаются публично — наружу идёт только client_price.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.models.catalog import CaseType, CaseTypeModel
from app.services import catalog as svc
from app.services import iphone_models as im

router = APIRouter()


class CaseModelOut(BaseModel):
    model_name: str
    is_available: bool
    photo_url: str | None
    in_stock: bool  # stock > 0 — гейт на выбор модели в мини-аппе


class CaseTypeOut(BaseModel):
    id: int
    name: str
    is_custom: bool
    description: str | None
    photo_url: str | None
    client_price: float
    models: list[CaseModelOut]
    collection_id: int | None = None
    collection_name: str | None = None
    created_at: datetime | None = None  # «Сначала новые»
    popularity: int = 0  # «Популярные»


class CollectionOut(BaseModel):
    id: int
    name: str
    cover_url: str | None


class CatalogFiltersOut(BaseModel):
    collections: list[CollectionOut]
    # Модели iPhone, для которых есть хотя бы один публичный дизайн — в порядке канона.
    models: list[str]


def _sorted_models(models: list[CaseTypeModel], canon: list[str]) -> list[CaseTypeModel]:
    rank = {name: i for i, name in enumerate(canon)}
    return sorted(models, key=lambda m: (rank.get(m.model_name, 10_000), m.model_name))


def _out(ct: CaseType, canon: list[str], popularity: int = 0) -> CaseTypeOut:
    return CaseTypeOut(
        id=ct.id,
        name=ct.name,
        is_custom=ct.is_custom,
        description=ct.description,
        photo_url=ct.photo_url,
        client_price=ct.client_price,
        models=[
            CaseModelOut(
                model_name=m.model_name,
                is_available=m.is_available,
                photo_url=m.photo_url,
                in_stock=m.stock > 0,
            )
            for m in _sorted_models(ct.models, canon)
            if m.is_available
        ],
        collection_id=ct.collection_id,
        collection_name=ct.collection.name if ct.collection else None,
        created_at=ct.created_at,
        popularity=popularity,
    )


@router.get("", response_model=list[CaseTypeOut])
async def list_case_types(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[CaseTypeOut]:
    """Публичный каталог готовых дизайнов. Кастомный чехол сюда не попадает никогда."""
    canon = await im.list_model_names(session)
    items = (await session.execute(svc.public_case_types())).scalars().all()
    pop = await svc.popularity(session, [ct.id for ct in items])
    return [_out(ct, canon, pop.get(ct.id, 0)) for ct in items]


@router.get("/filters", response_model=CatalogFiltersOut)
async def catalog_filters(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CatalogFiltersOut:
    """Значения фильтров каталога: лента коллекций и список моделей iPhone."""
    canon = await im.list_model_names(session)
    items = (await session.execute(svc.public_case_types())).scalars().all()
    used = {m.model_name for ct in items for m in ct.models if m.is_available}
    rank = {name: i for i, name in enumerate(canon)}
    return CatalogFiltersOut(
        collections=[
            CollectionOut(id=c.id, name=c.name, cover_url=c.cover_url)
            for c in await svc.public_collections(session)
        ],
        models=sorted(used, key=lambda n: (rank.get(n, 10_000), n)),
    )


@router.get("/custom", response_model=CaseTypeOut)
async def custom_case(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CaseTypeOut:
    """Карточка «Кастомный чехол» — вход только со страницы «Свой принт»."""
    ct = await svc.custom_case_type(session)
    if ct is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Кастомный чехол не настроен в каталоге")
    return _out(ct, await im.list_model_names(session))
