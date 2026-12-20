"""MAX: заказ попадает в CRM только после «Подтвердить», «Отменить» отменяет черновик."""

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

os.environ.setdefault("TG_BOT_TOKEN", "123456:test")

from bots.core import draft
from bots.core.backend import OrderCancelled
from bots.max import handlers, keyboards
from bots.max.states import OrderFlow
from bots.tests.test_tg_miniapp_order import FakeState


def _event(payload: str) -> SimpleNamespace:
    return SimpleNamespace(
        answer=AsyncMock(),
        bot=SimpleNamespace(send_message=AsyncMock()),
        message=SimpleNamespace(recipient=SimpleNamespace(chat_id=5)),
        callback=SimpleNamespace(payload=payload, user=SimpleNamespace(user_id=1, username="c")),
    )


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    backend = SimpleNamespace(
        upsert_client=AsyncMock(return_value={"id": 7, "phone": "+79001234567"}),
        mark_journey=AsyncMock(),
        confirm_order=AsyncMock(return_value={"id": 41, "is_custom": False}),
        cancel_draft=AsyncMock(return_value=True),
        get_order=AsyncMock(),
        client_orders=AsyncMock(return_value=[{"id": 41}]),
    )
    monkeypatch.setattr(handlers, "backend", backend)
    monkeypatch.setattr(draft, "backend", backend)
    monkeypatch.setattr(handlers, "_bot_identity", lambda bot: (None, None))
    monkeypatch.setattr(handlers, "texts", SimpleNamespace(get=lambda code, **kw: code))
    replace = AsyncMock()
    monkeypatch.setattr(handlers, "_replace", replace)
    pay = AsyncMock()
    monkeypatch.setattr(handlers, "_send_pay", pay)
    return SimpleNamespace(backend=backend, replace=replace, pay=pay)


def _payloads(kb) -> list[str]:
    return [b.payload for row in kb.payload.buttons for b in row]


def test_buttons_carry_order_number_and_filters_match() -> None:
    assert _payloads(keyboards.confirm_kb(41)) == ["order:confirm:41", "order:cancel:41"]
    labels = [b.text for row in keyboards.confirm_kb(41).payload.buttons for b in row]
    assert labels == ["✅ Подтвердить", "❌ Отменить"]
    assert draft.is_confirm("order:confirm:41") and draft.is_confirm("order:confirm")
    assert draft.is_cancel("order:cancel:41") and not draft.is_cancel("order:confirm:41")
    assert not draft.is_confirm("order:pick:41")


async def test_confirm_moves_draft_into_crm_then_pay(world) -> None:
    state = FakeState({"order_id": 41})
    await handlers.on_confirm(_event("order:confirm:41"), state)
    world.backend.confirm_order.assert_awaited_once_with(41)
    assert world.pay.await_args.args[2] == 41


async def test_confirm_custom_goes_to_materials(world) -> None:
    world.backend.confirm_order.return_value = {"id": 41, "is_custom": True}
    state = FakeState({"order_id": 41})
    await handlers.on_confirm(_event("order:confirm:41"), state)
    assert state.current == OrderFlow.waiting_materials
    world.pay.assert_not_awaited()


async def test_confirm_of_cancelled_order_stops(world) -> None:
    world.backend.confirm_order.side_effect = OrderCancelled("Заказ отменён.")
    state = FakeState({"order_id": 41})
    await handlers.on_confirm(_event("order:confirm:41"), state)
    world.pay.assert_not_awaited()
    assert world.replace.await_args.args[1] == "Заказ отменён."


async def test_back_cancels_draft_in_backend(world) -> None:
    state = FakeState({"order_id": 41})
    state.current = OrderFlow.confirming
    await handlers.on_cancel(_event("order:cancel:41"), state)
    world.backend.cancel_draft.assert_awaited_once_with(41)
    assert state.current is None
    assert "Заказ #41 отменён" in world.replace.await_args.args[1]


async def test_back_after_confirm_does_not_lie(world) -> None:
    world.backend.cancel_draft.return_value = False
    state = FakeState({"order_id": 41})
    state.current = OrderFlow.waiting_materials
    await handlers.on_cancel(_event("order:cancel:41"), state)
    assert "уже подтверждён" in world.replace.await_args.args[1]
    assert state.current == OrderFlow.waiting_materials


async def test_foreign_order_number_is_refused(world) -> None:
    event = _event("order:cancel:999")
    await handlers.on_cancel(event, FakeState())
    world.backend.cancel_draft.assert_not_awaited()
    event.answer.assert_awaited_once_with(notification="Этот заказ уже не в работе")
