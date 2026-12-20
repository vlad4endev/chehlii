"""Черновик заказа: клиент выбрал чехол в мини-приложении, но ещё не нажал «Подтвердить».

Заказ создаётся сразу при выборе: без id бот не покажет подтверждение (MAX открывает
бота deep-link'ом order_<id>). Но для магазина это ещё не заказ: клиент может нажать
«Назад» или просто уйти. Поэтому черновики не попадают в CRM, статистику и выгрузку —
заказ появляется там только после «Подтвердить» (статус «Согласован чехол»).
"""

from __future__ import annotations

from sqlalchemy import ColumnElement

from app.enums import OrderStatus
from app.models.order import Order

# Ждёт решения клиента: «Подтвердить» сделает заказом, «Назад» — отменённым черновиком.
DRAFT_STATUSES: tuple[OrderStatus, ...] = (
    OrderStatus.CASE_TYPE_SELECTED,
    OrderStatus.MODEL_SELECTED,
)
# Не показываются в CRM, статистике и выгрузке.
HIDDEN_FROM_CRM: tuple[OrderStatus, ...] = (*DRAFT_STATUSES, OrderStatus.DRAFT_CANCELLED)


def is_draft(status: OrderStatus | str | None) -> bool:
    return status in DRAFT_STATUSES


def not_draft() -> ColumnElement[bool]:
    """Условие для запросов CRM: только подтверждённые клиентом заказы."""
    return Order.status.not_in(HIDDEN_FROM_CRM)
