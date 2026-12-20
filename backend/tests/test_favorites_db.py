"""Серверное избранное мини-приложения.

Запуск: TEST_DATABASE_URL=postgresql+asyncpg://… pytest tests/test_favorites_db.py
"""

import os

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.v1 import favorites as api
from app.enums import Channel
from app.models.catalog import CaseType

DB_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DB_URL, reason="нужна PostgreSQL: TEST_DATABASE_URL")


@pytest.fixture
async def session():
    engine = create_async_engine(DB_URL)
    async with engine.connect() as conn:
        outer = await conn.begin()
        s = AsyncSession(
            bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        yield s
        await s.close()
        await outer.rollback()
    await engine.dispose()


async def test_toggle_favorite_is_per_channel_user(session: AsyncSession):
    case = CaseType(name="Избранное", cost=100, margin=50)
    session.add(case)
    await session.flush()

    empty = await api.list_favorites(session, Channel.TG, "fav-1")
    assert empty.case_type_ids == []

    added = await api.toggle_favorite(
        api.FavoriteToggleIn(channel=Channel.TG, channel_user_id="fav-1", case_type_id=case.id),
        session,
    )
    assert added.favorite is True
    assert added.case_type_ids == [case.id]

    other = await api.list_favorites(session, Channel.MAX, "fav-1")
    assert other.case_type_ids == []

    removed = await api.toggle_favorite(
        api.FavoriteToggleIn(channel=Channel.TG, channel_user_id="fav-1", case_type_id=case.id),
        session,
    )
    assert removed.favorite is False
    assert removed.case_type_ids == []
