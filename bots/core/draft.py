"""Подтверждение и отмена черновика заказа — общая логика TG и MAX.

Заказ создаётся при выборе в мини-приложении, но в CRM попадает только после
«Подтвердить». «Отменить» снимает черновик в базе, а не только сбрасывает диалог.
Номер заказа лежит в самой кнопке: «Отменить» на старом сообщении отменит именно тот
заказ, а не тот, что сейчас открыт в диалоге.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from bots.core.backend import OrderCancelled, backend

CB_CONFIRM = "order:confirm"
CB_CANCEL = "order:cancel"


def confirm_data(order_id: int | None) -> str:
    return f"{CB_CONFIRM}:{order_id}" if order_id else CB_CONFIRM


def cancel_data(order_id: int | None) -> str:
    return f"{CB_CANCEL}:{order_id}" if order_id else CB_CANCEL


def is_confirm(data: str | None) -> bool:
    return data == CB_CONFIRM or str(data or "").startswith(f"{CB_CONFIRM}:")


def is_cancel(data: str | None) -> bool:
    return data == CB_CANCEL or str(data or "").startswith(f"{CB_CANCEL}:")


def order_id_in(data: str | None) -> int | None:
    """Номер заказа из кнопки. None — старая кнопка без номера (берём из диалога)."""
    _, sep, tail = str(data or "").rpartition(":")
    if not sep or not tail.isdigit():
        return None
    return int(tail)


async def owned(client_id: int, order_id: int) -> bool:
    """Заказ из кнопки принадлежит этому клиенту и ещё в работе (защита от подмены id)."""
    try:
        orders = await backend.client_orders(client_id, scope="active")
    except Exception:  # noqa: BLE001
        logging.warning("draft: не удалось проверить заказ #%s", order_id, exc_info=True)
        return False
    return any(int(o.get("id") or 0) == order_id for o in orders)


@dataclass(frozen=True)
class Confirmed:
    order: dict | None  # None — backend не ответил; сценарий продолжаем (оплата подтвердит)
    cancelled_text: str | None = None  # заказ уже отменён — показать клиенту и остановиться


async def confirm(order_id: int) -> Confirmed:
    try:
        return Confirmed(await backend.confirm_order(order_id))
    except OrderCancelled as e:
        return Confirmed(None, e.message)
    except Exception:  # noqa: BLE001
        # Не блокируем клиента: ссылка на оплату и приём материалов тоже переводят
        # черновик в «Согласован чехол», заказ всё равно появится в CRM.
        logging.warning("draft: не удалось подтвердить заказ #%s", order_id, exc_info=True)
        return Confirmed(None)


async def cancel_text(order_id: int) -> tuple[bool, str]:
    """Отменить черновик. (сбросить_диалог, текст клиенту)."""
    try:
        cancelled = await backend.cancel_draft(order_id)
    except Exception:  # noqa: BLE001
        logging.warning("draft: не удалось отменить заказ #%s", order_id, exc_info=True)
        return False, "Не получилось отменить заказ — попробуйте ещё раз через минуту."
    if cancelled:
        return True, f"Заказ #{order_id} отменён. Вы в главном меню."
    return False, (
        f"Заказ #{order_id} уже подтверждён. Отменить его может менеджер — "
        "нажмите «Позвать человека»."
    )
