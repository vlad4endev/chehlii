"""Публичный каталог мини-приложения (ТЗ v5): коллекции, фильтры, скрытый «Кастомный чехол».

Запуск: TEST_DATABASE_URL=postgresql+asyncpg://… pytest tests/test_catalog_public_db.py
(каждый тест идёт в транзакции и откатывается).
"""

import json
import os

import pytest
from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.v1 import catalog as api
from app.api.v1 import miniapp as miniapp_api
from app.api.v1.admin import catalog as admin_api
from app.enums import Channel, OrderStatus
from app.models import CaseType, Client, Collection, Order
from app.models.catalog import CaseTypeModel
from app.models.settings import IntegrationSetting
from app.services import portfolio as pf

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
        # Изолируемся от данных, которые уже лежат в тестовой базе.
        await s.execute(update(CaseType).values(is_active=False))
        yield s
        await s.close()
        await outer.rollback()
    await engine.dispose()


async def _case(
    s: AsyncSession,
    name: str,
    *,
    collection: Collection | None = None,
    custom: bool = False,
    active: bool = True,
    models: tuple[str, ...] = ("iPhone 11",),
) -> CaseType:
    ct = CaseType(
        name=name,
        is_custom=custom,
        is_active=active,
        cost=400,
        margin=600,
        collection_id=collection.id if collection else None,
    )
    s.add(ct)
    await s.flush()
    for m in models:
        s.add(CaseTypeModel(case_type_id=ct.id, model_name=m, stock=3))
    await s.flush()
    return ct


async def _collection(s: AsyncSession, name: str, sort_order: int = 0) -> Collection:
    c = Collection(name=name, sort_order=sort_order)
    s.add(c)
    await s.flush()
    return c


async def _order(s: AsyncSession, ct: CaseType, status: OrderStatus) -> None:
    client = Client(channel=Channel.TG, channel_user_id=f"u-{ct.id}-{status}")
    s.add(client)
    await s.flush()
    s.add(Order(client_id=client.id, case_type_id=ct.id, model_name="iPhone 11", status=status))
    await s.flush()


async def test_catalog_hides_custom_and_inactive(session) -> None:
    graphic = await _collection(session, "Графика T")
    public = await _case(session, "Линия T", collection=graphic)
    await _case(session, "Кастомный чехол T", custom=True)
    await _case(session, "Выключенный T", active=False)

    items = await api.list_case_types(session)

    assert [i.id for i in items] == [public.id]
    assert items[0].collection_id == graphic.id
    assert items[0].collection_name == "Графика T"
    assert items[0].created_at is not None


async def test_popularity_counts_orders_except_cancelled(session) -> None:
    ct = await _case(session, "Популярный T")
    await _order(session, ct, OrderStatus.MODEL_SELECTED)
    await _order(session, ct, OrderStatus.DELIVERED)
    await _order(session, ct, OrderStatus.CANCELLED)

    [item] = await api.list_case_types(session)

    assert item.popularity == 2


async def test_filters_list_only_collections_and_models_of_public_designs(session) -> None:
    letters = await _collection(session, "Буквы T", sort_order=2)
    graphic = await _collection(session, "Графика T", sort_order=1)
    empty = await _collection(session, "Пустая T")
    custom_only = await _collection(session, "Только кастом T")
    await _case(session, "Молоко T", collection=letters, models=("iPhone 15", "iPhone 11"))
    await _case(session, "Линия T", collection=graphic, models=("iPhone 11",))
    await _case(session, "Кастом T", collection=custom_only, custom=True, models=("iPhone 16",))

    filters = await api.catalog_filters(session)

    names = [c.name for c in filters.collections]
    assert names == ["Графика T", "Буквы T"]  # порядок — sort_order
    assert empty.name not in names
    assert filters.models == ["iPhone 11", "iPhone 15"]  # порядок канона, без моделей кастома


async def test_custom_endpoint_returns_hidden_custom_case(session) -> None:
    custom = await _case(session, "Кастомный чехол T", custom=True, models=("iPhone 13",))

    item = await api.custom_case(session)

    assert item.id == custom.id
    assert item.is_custom is True
    assert [m.model_name for m in item.models] == ["iPhone 13"]


async def test_custom_endpoint_404_when_not_configured(session) -> None:
    await _case(session, "Только готовые T")

    with pytest.raises(HTTPException) as exc:
        await api.custom_case(session)

    assert exc.value.status_code == 404


async def test_admin_update_without_collection_keeps_it(session) -> None:
    graphic = await _collection(session, "Графика T")
    ct = await _case(session, "Линия T", collection=graphic)
    payload = admin_api.CaseTypeIn(name="Линия T2", cost=400, margin=600)  # старый клиент

    out = await admin_api.update_case_type(ct.id, payload, None, session)

    assert out.collection_id == graphic.id


async def test_admin_update_rejects_unknown_collection(session) -> None:
    ct = await _case(session, "Линия T")
    payload = admin_api.CaseTypeIn(name="Линия T", collection_id=987_654)

    with pytest.raises(HTTPException) as exc:
        await admin_api.update_case_type(ct.id, payload, None, session)

    assert exc.value.status_code == 422


async def test_portfolio_publishes_only_with_client_consent(session) -> None:
    await pf.save(
        session,
        [
            pf.PortfolioItem(image_url="/media/a.jpg", caption="Фото вдвоём", client_consent=True),
            pf.PortfolioItem(image_url="/media/b.jpg", caption="Без согласия"),
        ],
    )

    items = await miniapp_api.get_portfolio(session)

    assert [(i.image_url, i.caption) for i in items] == [("/media/a.jpg", "Фото вдвоём")]


async def test_portfolio_broken_value_gives_empty_gallery(session) -> None:
    row = await session.get(IntegrationSetting, pf.KEY)
    if row is None:
        session.add(IntegrationSetting(key=pf.KEY, value="{not json"))
    else:
        row.value = json.dumps([{"caption": "без картинки"}])
    await session.flush()

    assert await miniapp_api.get_portfolio(session) == []


async def test_admin_collections_crud(session) -> None:
    from app.api.v1.admin import collections as col_api

    body = col_api.CollectionIn(name="  Волны T ", sort_order=3)
    created = await col_api.create_collection(body, None, session)
    assert created.name == "Волны T"

    with pytest.raises(HTTPException) as exc:
        await col_api.create_collection(col_api.CollectionIn(name="Волны T"), None, session)
    assert exc.value.status_code == 409

    ct = await _case(session, "Волна T", collection=await session.get(Collection, created.id))
    [listed] = [c for c in await col_api.list_collections(None, session) if c.id == created.id]
    assert listed.designs_count == 1

    await col_api.delete_collection(created.id, None, session)
    await session.refresh(ct)
    assert ct.collection_id is None  # дизайн остаётся в каталоге без коллекции


async def test_miniapp_images_empty_by_default_and_saved(session) -> None:
    from app.api.v1.admin import miniapp as admin_miniapp
    from app.services import miniapp_images as mi

    row = await session.get(IntegrationSetting, mi.KEY)
    if row is not None:
        await session.delete(row)
        await session.flush()
    assert await miniapp_api.get_images(session) == mi.MiniappImages()

    saved = await admin_miniapp.save_images(
        mi.MiniappImages(home_catalog="/media/home.jpg", tech_mirror=""), None, session
    )

    # Пустая строка из формы — «картинки нет», а не пустой URL.
    assert saved.tech_mirror is None
    public = await miniapp_api.get_images(session)
    assert public.home_catalog == "/media/home.jpg"
    assert public.tech_mirror is None


async def test_miniapp_images_broken_value_falls_back_to_placeholders(session) -> None:
    from app.services import miniapp_images as mi

    row = await session.get(IntegrationSetting, mi.KEY)
    if row is None:
        session.add(IntegrationSetting(key=mi.KEY, value="{not json"))
    else:
        row.value = "{not json"
    await session.flush()

    assert await miniapp_api.get_images(session) == mi.MiniappImages()
