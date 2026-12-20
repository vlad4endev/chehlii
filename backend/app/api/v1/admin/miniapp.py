"""Настройки мини-приложения (Админ): лендинг, картинки блоков ТЗ v5, галерея работ."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.admin.deps import AdminOnly
from app.core.database import get_session
from app.models.settings import IntegrationSetting
from app.services import integrations
from app.services import miniapp_images as mi
from app.services import portfolio as pf

router = APIRouter()


class HeroIn(BaseModel):
    image_url: str | None = None
    title: str | None = None
    glb_url: str | None = None


class HeroOut(BaseModel):
    image_url: str | None
    title: str | None
    glb_url: str | None


@router.get("/hero", response_model=HeroOut)
async def read_hero(
    _: AdminOnly, session: Annotated[AsyncSession, Depends(get_session)]
) -> HeroOut:
    return HeroOut(
        image_url=await integrations.get(session, "miniapp.hero_image_url"),
        title=await integrations.get(session, "miniapp.hero_title"),
        glb_url=await integrations.get(session, "miniapp.hero_glb_url"),
    )


@router.put("/hero", response_model=HeroOut)
async def save_hero(
    body: HeroIn, _: AdminOnly, session: Annotated[AsyncSession, Depends(get_session)]
) -> HeroOut:
    # Пишем напрямую — integrations.set_many фильтрует по INTEGRATION_SCHEMA.
    for key, val in [
        ("miniapp.hero_image_url", body.image_url or ""),
        ("miniapp.hero_title", body.title or ""),
        ("miniapp.hero_glb_url", body.glb_url or ""),
    ]:
        row = await session.get(IntegrationSetting, key)
        if row is None:
            session.add(IntegrationSetting(key=key, value=val))
        else:
            row.value = val
    await session.commit()
    return HeroOut(image_url=body.image_url, title=body.title, glb_url=body.glb_url)


class PortfolioIn(BaseModel):
    items: list[pf.PortfolioItem] = Field(max_length=pf.MAX_ITEMS)


@router.get("/portfolio", response_model=list[pf.PortfolioItem])
async def read_portfolio(
    _: AdminOnly, session: Annotated[AsyncSession, Depends(get_session)]
) -> list[pf.PortfolioItem]:
    return await pf.load(session)


@router.put("/portfolio", response_model=list[pf.PortfolioItem])
async def save_portfolio(
    body: PortfolioIn, _: AdminOnly, session: Annotated[AsyncSession, Depends(get_session)]
) -> list[pf.PortfolioItem]:
    """Сохраняет галерею целиком (порядок = порядок в мини-приложении)."""
    return await pf.save(session, body.items)


@router.get("/images", response_model=mi.MiniappImages)
async def read_images(
    _: AdminOnly, session: Annotated[AsyncSession, Depends(get_session)]
) -> mi.MiniappImages:
    return await mi.load(session)


@router.put("/images", response_model=mi.MiniappImages)
async def save_images(
    body: mi.MiniappImages, _: AdminOnly, session: Annotated[AsyncSession, Depends(get_session)]
) -> mi.MiniappImages:
    """Сохраняет все пять картинок разом; пустое значение возвращает заглушку."""
    return await mi.save(session, body)
