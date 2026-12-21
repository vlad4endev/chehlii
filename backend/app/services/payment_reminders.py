"""Напоминания об оплате и авто-отмена неоплаченного заказа.

После выставления ссылки клиент получает не больше двух напоминаний, не чаще
одного раза в сутки (по умолчанию через 24 ч и 48 ч). Если оплаты нет 72 ч —
заказ переходит в cancelled и клиенту уходит msg_cancel. Повторный проход не
дублирует уже отправленное: у заказа хранится payment_reminder_stage.
Повторный запрос ссылки оплаты отсчёт не сбрасывает.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import SessionLocal
from app.enums import OrderStatus
from app.models.client import Client
from app.models.messaging import OutboundMessage
from app.models.order import Order, OrderStatusHistory
from app.services import stock
from app.services.order_status_notify import scenario_text

log = logging.getLogger(__name__)

AWAITING_PAYMENT = (OrderStatus.PREPAYMENT_ISSUED, OrderStatus.POSTPAYMENT_ISSUED)
REMINDER_CODES = ("msg_remind_1", "msg_remind_2", "msg_remind_3", "msg_remind_4")
DAY_MINUTES = 24 * 60
MAX_REMINDERS = 2
_FALLBACK = {
    "msg_remind_1": "Напоминаем: заказ ждёт оплаты.",
    "msg_remind_2": "Напоминаем об оплате заказа.",
    "msg_remind_3": "Ваш заказ всё ещё ждёт оплаты.",
    "msg_remind_4": "Последнее напоминание: оплатите заказ, иначе он отменится.",
    "msg_cancel": "Заказ отменён из-за отсутствия оплаты.",
}


def reminder_schedule(raw: list[int]) -> list[int]:
    """Не больше двух напоминаний и не чаще одного раза в сутки.

    Короткие сроки из старой настройки (5 мин, 45 мин, 3 ч) отбрасываются:
    иначе клиент получает одно и то же сообщение несколько раз за день.
    """
    picked: list[int] = []
    for minutes in sorted({m for m in raw if m >= DAY_MINUTES}):
        if picked and minutes - picked[-1] < DAY_MINUTES:
            continue
        picked.append(minutes)
        if len(picked) == MAX_REMINDERS:
            return picked
    if not picked:
        return [DAY_MINUTES, DAY_MINUTES * 2]
    if len(picked) == 1:
        return [picked[0], picked[0] + DAY_MINUTES]
    return picked


def arm_payment_timer(order: Order, now: datetime | None = None, *, restart: bool = False) -> None:
    """Запомнить момент ссылки и начать отсчёт напоминаний.

    Повторный запрос той же ссылки отсчёт не сбрасывает. restart=True — новая
    выдача оплаты: другой этап или ручная смена статуса.
    """
    if not restart and order.payment_link_issued_at is not None:
        return
    order.payment_link_issued_at = now or datetime.now(UTC)
    order.payment_reminder_stage = 0


def due_reminder_stage(elapsed: timedelta, offsets_minutes: list[int], already_sent: int) -> int:
    """Сколько напоминаний уже должно быть отправлено к этому моменту.

    Если сервер пропустил несколько сроков, возвращаем только последний due-этап:
    клиент получает одно актуальное напоминание, а не пачку сразу.
    """
    due = already_sent
    for index, minutes in enumerate(offsets_minutes, start=1):
        if elapsed >= timedelta(minutes=minutes):
            due = index
    return due


def _pay_kind(status: OrderStatus) -> str:
    return "prepayment" if status == OrderStatus.PREPAYMENT_ISSUED else "postpayment"


def _queue_pay(client: Client, order: Order, text: str) -> OutboundMessage:
    return OutboundMessage(
        client_id=client.id,
        channel=client.channel,
        channel_user_id=client.channel_user_id,
        order_id=order.id,
        kind="pay",
        text=text,
        media=[{"type": "pay", "kind": _pay_kind(order.status)}],
    )


def _queue_text(client: Client, order: Order, text: str) -> OutboundMessage:
    return OutboundMessage(
        client_id=client.id,
        channel=client.channel,
        channel_user_id=client.channel_user_id,
        order_id=order.id,
        kind="text",
        text=text,
    )


async def _text(session: AsyncSession, code: str) -> str:
    text = await scenario_text(session, code)
    if not text or text == code:
        return _FALLBACK.get(code, code)
    return text


async def process_due(session: AsyncSession, now: datetime | None = None) -> dict[str, int]:
    """Один проход: напоминания и авто-отмена. Коммит — на вызывающем."""
    now = now or datetime.now(UTC)
    offsets = reminder_schedule(settings.reminder_offsets_minutes)
    cancel_after = timedelta(hours=settings.order_autocancel_hours)
    reminded = 0
    cancelled = 0

    orders = (
        await session.scalars(
            select(Order).where(
                Order.deleted_at.is_(None),
                Order.status.in_(AWAITING_PAYMENT),
                Order.payment_link_issued_at.is_not(None),
            )
        )
    ).all()

    for order in orders:
        issued = order.payment_link_issued_at
        if issued is None:
            continue
        if issued.tzinfo is None:
            issued = issued.replace(tzinfo=UTC)
        elapsed = now - issued
        client = await session.get(Client, order.client_id)

        if elapsed >= cancel_after:
            if order.status not in AWAITING_PAYMENT:
                continue
            order.status = OrderStatus.CANCELLED
            await stock.restore_for_order(session, order)
            session.add(
                OrderStatusHistory(
                    order_id=order.id,
                    status=OrderStatus.CANCELLED,
                    changed_by="system",
                    trigger="Авто-отмена: нет оплаты",
                    created_at=now,
                )
            )
            if client is not None and client.deleted_at is None:
                session.add(_queue_text(client, order, await _text(session, "msg_cancel")))
            cancelled += 1
            continue

        target = due_reminder_stage(elapsed, offsets, order.payment_reminder_stage or 0)
        if target <= (order.payment_reminder_stage or 0):
            continue
        code = REMINDER_CODES[min(target, len(REMINDER_CODES)) - 1]
        if client is not None and client.deleted_at is None:
            session.add(_queue_pay(client, order, await _text(session, code)))
        order.payment_reminder_stage = target
        reminded += 1

    return {"reminded": reminded, "cancelled": cancelled}


async def run_once() -> dict[str, int]:
    async with SessionLocal() as session:
        result = await process_due(session)
        await session.commit()
        return result


async def reminder_loop() -> None:
    """Фоновый цикл backend. Ошибка одного прохода не останавливает следующие."""
    interval = max(15, settings.scheduler_interval_seconds)
    while True:
        try:
            result = await run_once()
            if result["reminded"] or result["cancelled"]:
                log.info(
                    "payment reminders: reminded=%s cancelled=%s",
                    result["reminded"],
                    result["cancelled"],
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("payment reminder tick failed")
        await asyncio.sleep(interval)
