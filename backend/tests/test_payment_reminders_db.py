"""Напоминания и авто-отмена на PostgreSQL.

Запуск: TEST_DATABASE_URL=postgresql+asyncpg://… pytest tests/test_payment_reminders_db.py
"""

import os
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.enums import CaseBranch, Channel, OrderStatus
from app.models import CaseType, Client, Order
from app.models.messaging import OutboundMessage
from app.services.payment_reminders import process_due

DB_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DB_URL, reason="нужна PostgreSQL: TEST_DATABASE_URL")

UID = "remind-user"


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


async def _order(
    session: AsyncSession, *, issued_at: datetime, status=OrderStatus.PREPAYMENT_ISSUED
):
    client = Client(channel=Channel.TG, channel_user_id=UID, slave_code="CHLREMIND")
    session.add(client)
    await session.flush()
    case = CaseType(name="Напоминание", cost=100, margin=50)
    session.add(case)
    await session.flush()
    order = Order(
        client_id=client.id,
        case_type_id=case.id,
        branch=CaseBranch.CUSTOM,
        model_name="iPhone 15",
        status=status,
        payment_link_issued_at=issued_at,
        payment_reminder_stage=0,
    )
    session.add(order)
    await session.flush()
    return order


async def test_reminder_is_not_sent_in_the_first_day(session: AsyncSession):
    now = datetime.now(UTC)
    order = await _order(session, issued_at=now - timedelta(minutes=6))
    result = await process_due(session, now)
    assert result == {"reminded": 0, "cancelled": 0}
    assert order.payment_reminder_stage == 0
    queued = await session.scalar(
        select(OutboundMessage).where(OutboundMessage.order_id == order.id)
    )
    assert queued is None


async def test_first_reminder_is_queued_after_one_day(session: AsyncSession):
    now = datetime.now(UTC)
    order = await _order(session, issued_at=now - timedelta(hours=24, minutes=1))
    result = await process_due(session, now)
    assert result == {"reminded": 1, "cancelled": 0}
    assert order.payment_reminder_stage == 1
    msg = await session.scalar(select(OutboundMessage).where(OutboundMessage.order_id == order.id))
    assert msg is not None
    assert msg.kind == "pay"
    assert "Напоминаем" in (msg.text or "")


async def test_second_tick_does_not_repeat_reminder(session: AsyncSession):
    now = datetime.now(UTC)
    await _order(session, issued_at=now - timedelta(hours=24, minutes=1))
    await process_due(session, now)
    again = await process_due(session, now)
    assert again["reminded"] == 0
    count = len((await session.scalars(select(OutboundMessage))).all())
    assert count == 1


async def test_unpaid_order_cancels_after_deadline(session: AsyncSession):
    now = datetime.now(UTC)
    order = await _order(session, issued_at=now - timedelta(hours=73))
    result = await process_due(session, now)
    assert result["cancelled"] == 1
    assert order.status == OrderStatus.CANCELLED
    msg = await session.scalar(select(OutboundMessage).where(OutboundMessage.order_id == order.id))
    assert msg is not None
    assert msg.kind == "text"
