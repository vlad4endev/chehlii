"""Возврат клиента к заказу: активные заказы и повторная отправка макета (реальная PostgreSQL).

Баг клиента: удалил чат с ботом → /start → «Мои оплаты» отвечали «Пока нет заказов»,
хотя заказ висел на оплате: эндпоинт отдавал только заказы на этапе доставки.
"""

import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select, update

DB_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DB_URL, reason="нужна PostgreSQL: TEST_DATABASE_URL")


@pytest.fixture
async def world():
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    from app.enums import CaseBranch
    from app.models import CaseType, Client, Order
    from app.models.messaging import OutboundMessage

    engine = create_async_engine(DB_URL)
    async with engine.connect() as conn:
        outer = await conn.begin()
        s = AsyncSession(
            bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        case = CaseType(
            name="Кастом", plate_type="black", cost=900, margin=600, is_active=True, is_custom=True
        )
        me = Client(channel="tg", channel_user_id="resume-me")
        other = Client(channel="tg", channel_user_id="resume-other")
        s.add_all([case, me, other])
        await s.flush()

        async def make(status: str, *, client=me, **kw) -> Order:
            order = Order(
                client_id=client.id,
                case_type_id=case.id,
                model_name="iPhone 15",
                branch=CaseBranch.CUSTOM,
                status=status,
                cost=900,
                margin=600,
                **kw,
            )
            s.add(order)
            await s.flush()
            return order

        async def outbox(order_id: int) -> list:
            rows = await s.scalars(
                select(OutboundMessage).where(OutboundMessage.order_id == order_id)
            )
            return list(rows)

        yield SimpleNamespace(session=s, me=me, other=other, make=make, outbox=outbox)
        await s.execute(delete(OutboundMessage))
        await s.close()
        await outer.rollback()
    await engine.dispose()


async def _ids(world, scope: str) -> list[int]:
    from app.api.v1.clients import client_orders

    rows = await client_orders(world.me.id, world.session, scope=scope)
    return [r.id for r in rows]


async def test_active_scope_returns_orders_waiting_for_client(world) -> None:
    from app.models import Order

    pay = await world.make("prepayment_issued")
    mockup = await world.make("mockup_sent", mockup_url="/media/m.jpg")
    design = await world.make("design_in_progress")
    dlv = await world.make("postpayment_paid")
    fresh_draft = await world.make("case_confirmed")
    stale_draft = await world.make("case_confirmed")
    await world.make("cancelled")
    await world.make("delivered")
    await world.make("review_received")
    await world.make("prepayment_issued", client=world.other)
    await world.make("prepayment_issued", deleted_at=datetime.now(UTC))
    await world.session.execute(
        update(Order)
        .where(Order.id == stale_draft.id)
        .values(updated_at=datetime.now(UTC) - timedelta(days=8))
    )

    ids = await _ids(world, "active")

    assert sorted(ids) == sorted([pay.id, mockup.id, design.id, dlv.id, fresh_draft.id]), (
        "только незавершённые свои заказы, без старых черновиков"
    )


async def test_active_order_carries_resume_hints(world) -> None:
    from app.api.v1.clients import client_orders

    await world.make("mockup_sent", mockup_url="/media/m.jpg")
    [row] = await client_orders(world.me.id, world.session, scope="active")
    assert row.is_custom is True
    assert row.has_mockup is True


async def test_delivery_scope_is_unchanged(world) -> None:
    await world.make("prepayment_issued")
    dlv = await world.make("delivery_payment")
    shipped = await world.make("shipped")
    assert sorted(await _ids(world, "delivery")) == sorted([dlv.id, shipped.id])


async def test_resend_mockup_queues_same_message_with_buttons(world) -> None:
    from app.api.v1.orders import resend_mockup

    order = await world.make("mockup_sent", mockup_url="/media/m.jpg")
    res = await resend_mockup(order.id, world.session)
    assert res.queued is True
    [msg] = await world.outbox(order.id)
    assert msg.kind == "mockup"
    assert msg.attachment_url == "/media/m.jpg"
    assert msg.channel_user_id == "resume-me"
    await world.session.refresh(order)
    assert order.status == "mockup_sent", "повторная отправка не двигает статус"


@pytest.mark.parametrize(
    ("status", "url"),
    [("mockup_sent", None), ("mockup_approval", "/media/m.jpg"), ("design_in_progress", None)],
)
async def test_resend_mockup_skips_when_nothing_to_answer(world, status, url) -> None:
    from app.api.v1.orders import resend_mockup

    order = await world.make(status, mockup_url=url)
    res = await resend_mockup(order.id, world.session)
    assert res.queued is False
    assert await world.outbox(order.id) == []


async def test_resend_mockup_unknown_order_is_404(world) -> None:
    from app.api.v1.orders import resend_mockup

    with pytest.raises(HTTPException) as e:
        await resend_mockup(10**9, world.session)
    assert e.value.status_code == 404
