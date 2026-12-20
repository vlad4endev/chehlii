"""Публичные настройки мини-приложения (главная картинка + текст + GLB).

Хранится в integration_settings (ключи miniapp.hero_*).
Правится через /admin/miniapp (только Админ), см. admin/miniapp.py.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.services import integrations
from app.services import miniapp_images as mi
from app.services import portfolio as pf

router = APIRouter()


class Hero(BaseModel):
    image_url: str | None
    title: str | None
    glb_url: str | None = None


@router.get("/hero", response_model=Hero)
async def get_hero(session: Annotated[AsyncSession, Depends(get_session)]) -> Hero:
    return Hero(
        image_url=await integrations.get(session, "miniapp.hero_image_url"),
        title=await integrations.get(session, "miniapp.hero_title"),
        glb_url=await integrations.get(session, "miniapp.hero_glb_url"),
    )


class PortfolioOut(BaseModel):
    image_url: str
    caption: str


@router.get("/portfolio", response_model=list[PortfolioOut])
async def get_portfolio(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[PortfolioOut]:
    """Выполненные заказы для галереи «Что мы делаем» — только с разрешением клиента."""
    items = pf.published(await pf.load(session))
    return [PortfolioOut(image_url=i.image_url, caption=i.caption) for i in items]


@router.get("/images", response_model=mi.MiniappImages)
async def get_images(session: Annotated[AsyncSession, Depends(get_session)]) -> mi.MiniappImages:
    """Фото блоков главной и технологий печати; null — показать встроенную заглушку."""
    return await mi.load(session)
