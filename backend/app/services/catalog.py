"""Витрина каталога: что видит клиент в мини-приложении (ТЗ v5).

Правило видимости одно для всех публичных выдач: в каталог, коллекции и фильтры попадают
только активные готовые дизайны. Кастомный чехол (is_custom) в каталоге скрыт всегда —
в него ведёт только кнопка «Заказать» на странице «Свой принт» (см. custom_case_type).
"""

from __future__ import annotations

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.enums import OrderStatus
from app.models.catalog import CaseType, Collection
from app.models.order import Order


def public_case_types() -> Select[tuple[CaseType]]:
    """Публичные дизайны каталога: активные и не кастомные."""
    return (
        select(CaseType)
        .where(CaseType.is_active.is_(True), CaseType.is_custom.is_(False))
        .options(selectinload(CaseType.models))
        .order_by(CaseType.id)
    )


async def custom_case_type(session: AsyncSession) -> CaseType | None:
    """Карточка «Кастомный чехол»: первый активный кастомный тип (их держат в одном экземпляре)."""
    result = await session.execute(
        select(CaseType)
        .where(CaseType.is_active.is_(True), CaseType.is_custom.is_(True))
        .options(selectinload(CaseType.models))
        .order_by(CaseType.id)
        .limit(1)
    )
    return result.scalar_one_or_none()


async def popularity(session: AsyncSession, case_type_ids: list[int]) -> dict[int, int]:
    """Популярность дизайна = число неотменённых заказов.

    Источник рейтинга по ТЗ ещё согласуется — здесь единственное место, которое его считает.
    """
    if not case_type_ids:
        return {}
    rows = await session.execute(
        select(Order.case_type_id, func.count(Order.id))
        .where(Order.case_type_id.in_(case_type_ids), Order.status != OrderStatus.CANCELLED)
        .group_by(Order.case_type_id)
    )
    return dict(rows.tuples().all())


async def public_collections(session: AsyncSession) -> list[Collection]:
    """Коллекции для ленты: активные и с хотя бы одним публичным дизайном."""
    public_ids = public_case_types().with_only_columns(CaseType.collection_id).order_by(None)
    result = await session.execute(
        select(Collection)
        .where(Collection.is_active.is_(True), Collection.id.in_(public_ids))
        .order_by(Collection.sort_order, Collection.id)
    )
    return list(result.scalars().all())
