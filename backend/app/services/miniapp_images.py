"""Картинки мини-приложения по ТЗ v5, которые заказчик выбирает сам.

На главной — по фото к блокам «Готовый дизайн» и «Свой принт», на странице «Свой принт» —
по крупному фрагменту чехла для каждой из трёх технологий печати. Пока картинка не
загружена, мини-приложение рисует свою заглушку. Хранится JSON-ом в integration_settings.
"""

from __future__ import annotations

import json

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.settings import IntegrationSetting

KEY = "miniapp.images"

Url = str | None


class MiniappImages(BaseModel):
    home_catalog: Url = Field(default=None, max_length=1024)
    home_custom: Url = Field(default=None, max_length=1024)
    tech_classic: Url = Field(default=None, max_length=1024)
    tech_mirror: Url = Field(default=None, max_length=1024)
    tech_matte: Url = Field(default=None, max_length=1024)


def _clean(images: MiniappImages) -> MiniappImages:
    # Пустая строка из формы = «картинки нет», чтобы фронт не ходил за пустым URL.
    return MiniappImages(**{k: (v or None) for k, v in images.model_dump().items()})


async def load(session: AsyncSession) -> MiniappImages:
    row = await session.get(IntegrationSetting, KEY)
    if row is None or not row.value:
        return MiniappImages()
    try:
        return _clean(MiniappImages.model_validate(json.loads(row.value)))
    except (ValueError, ValidationError):
        # Битое значение не должно ронять мини-приложение — покажем заглушки.
        return MiniappImages()


async def save(session: AsyncSession, images: MiniappImages) -> MiniappImages:
    images = _clean(images)
    value = images.model_dump_json()
    row = await session.get(IntegrationSetting, KEY)
    if row is None:
        session.add(IntegrationSetting(key=KEY, value=value))
    else:
        row.value = value
    await session.commit()
    return images
