"""Галерея «Что мы делаем» на странице «Свой принт» (ТЗ v5, блок 2).

Список работ хранится JSON-ом в integration_settings (ключ miniapp.portfolio) и правится
в AdminUI. Публикуются только работы, где админ отметил разрешение клиента на публикацию.
"""

from __future__ import annotations

import json

from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.settings import IntegrationSetting

KEY = "miniapp.portfolio"
MAX_ITEMS = 60


class PortfolioItem(BaseModel):
    image_url: str = Field(min_length=1, max_length=1024)
    caption: str = Field(default="", max_length=80)  # кратко — идея работы
    client_consent: bool = False  # клиент разрешил публиковать фото


_LIST = TypeAdapter(list[PortfolioItem])


async def load(session: AsyncSession) -> list[PortfolioItem]:
    row = await session.get(IntegrationSetting, KEY)
    if row is None or not row.value:
        return []
    try:
        return _LIST.validate_python(json.loads(row.value))
    except (ValueError, ValidationError):
        # Битое значение не должно ронять мини-приложение — галерея просто пустая.
        return []


async def save(session: AsyncSession, items: list[PortfolioItem]) -> list[PortfolioItem]:
    value = json.dumps([i.model_dump() for i in items], ensure_ascii=False)
    row = await session.get(IntegrationSetting, KEY)
    if row is None:
        session.add(IntegrationSetting(key=KEY, value=value))
    else:
        row.value = value
    await session.commit()
    return items


def published(items: list[PortfolioItem]) -> list[PortfolioItem]:
    """Только работы с разрешением клиента — остальные наружу не уходят."""
    return [i for i in items if i.client_consent]
