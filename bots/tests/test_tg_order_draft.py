"""Telegram: заказ попадает в CRM только после «Подтвердить», «Отменить» отменяет черновик.

Баг заказчика: клиент выбрал чехол, не подтвердил и нажал отмену — в боте «Заказ отменён»,
а в CRM висел левый заказ. Теперь «Подтвердить» и «Отменить» сообщают backend'у о решении,
номер заказа лежит в самой кнопке.
"""

import os
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

os.environ.setdefault("TG_BOT_TOKEN", "123456:test")

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from bots.core import draft
from bots.core.backend import OrderCancelled
from bots.tg import handlers
from bots.tg.keyboards import confirm_kb
from bots.tg.middlewares import install
from bots.tg.states import OrderFlow


def _dispatcher() -> Dispatcher:
    """Роутер подключается к диспетчеру один раз на процесс — берём уже готовый."""
    parent = handlers.router.parent_router
    if isinstance(parent, Dispatcher):
        return parent
    dp = Dispatcher(storage=MemoryStorage())
    install(dp)
    dp.include_router(handlers.router)
    return dp


BOT = Bot("123456:test")
DP = _dispatcher()
_counter = iter(range(500_000, 600_000))

STANDARD = {"id": 41, "is_custom": False, "status": "case_confirmed"}
CUSTOM = {"id": 42, "is_custom": True, "status": "case_confirmed"}


class Client_:
    """Один клиент: свой chat_id, нажатия кнопок через настоящий Dispatcher."""

    def __init__(self) -> None:
        self.uid = next(_counter)
        self.key = StorageKey(bot_id=BOT.id, chat_id=self.uid, user_id=self.uid)
        self.update_id = 0

    async def seed(self, state, **data) -> None:
        await DP.storage.set_state(self.key, state.state if state else None)
        await DP.storage.set_data(self.key, data)

    async def state(self) -> str | None:
        return await DP.storage.get_state(self.key)

    async def press(self, data: str) -> None:
        self.update_id += 1
        bot_msg = Message(
            message_id=self.update_id,
            date=datetime.now(),
            chat=Chat(id=self.uid, type="private"),
            from_user=User(id=1, is_bot=True, first_name="bot"),
            text="Заказ #41: подтвердите",
        )
        cb = CallbackQuery(
            id=str(self.update_id),
            from_user=User(id=self.uid, is_bot=False, first_name="Клиент"),
            chat_instance="ci",
            data=data,
            message=bot_msg,
        )
        await DP.feed_update(BOT, Update(update_id=self.update_id, callback_query=cb))


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    sent: list[str] = []
    alerts: list[str] = []

    async def fake_call(self, method, request_timeout=None):
        if type(method).__name__ == "AnswerCallbackQuery":
            if method.text:
                alerts.append(method.text)
            return True
        sent.append(getattr(method, "text", "") or "")
        return True

    monkeypatch.setattr(Bot, "__call__", fake_call)
    backend = SimpleNamespace(
        upsert_client=AsyncMock(return_value={"id": 7, "phone": "+79001234567"}),
        mark_journey=AsyncMock(),
        confirm_order=AsyncMock(return_value=STANDARD),
        cancel_draft=AsyncMock(return_value=True),
        get_order=AsyncMock(return_value=STANDARD),
        client_orders=AsyncMock(return_value=[{"id": 41}, {"id": 42}]),
        consult_is_open=AsyncMock(return_value=False),
        consult_take_pending=AsyncMock(return_value=None),
    )
    monkeypatch.setattr(handlers, "backend", backend)
    monkeypatch.setattr(draft, "backend", backend)
    monkeypatch.setattr("bots.tg.pending_fsm.backend", backend)
    monkeypatch.setattr(handlers.review, "has_pending", AsyncMock(return_value=False))
    monkeypatch.setattr(handlers, "texts", SimpleNamespace(get=lambda code, **kw: code))
    pay = AsyncMock(return_value=handlers.payments.PayBlock("💳 К оплате", []))
    monkeypatch.setattr(handlers.payments, "block", pay)
    return SimpleNamespace(backend=backend, sent=sent, alerts=alerts, pay=pay)


def test_buttons_carry_order_number() -> None:
    row = confirm_kb(41).inline_keyboard[0]
    assert [b.callback_data for b in row] == ["order:confirm:41", "order:cancel:41"]
    assert [b.text for b in row] == ["✅ Подтвердить", "❌ Отменить"]


async def test_confirm_moves_draft_into_crm_then_pay(world) -> None:
    chat = Client_()
    await chat.seed(OrderFlow.confirming, order_id=41, is_custom=False)
    await chat.press("order:confirm:41")
    world.backend.confirm_order.assert_awaited_once_with(41)
    world.pay.assert_awaited_once_with(41)
    assert await chat.state() is None


async def test_confirm_custom_goes_to_materials(world) -> None:
    world.backend.confirm_order.return_value = CUSTOM
    chat = Client_()
    await chat.seed(OrderFlow.confirming, order_id=42, is_custom=False)
    await chat.press("order:confirm:42")
    world.backend.confirm_order.assert_awaited_once_with(42)
    assert await chat.state() == OrderFlow.waiting_materials.state


async def test_old_button_without_number_uses_dialog_order(world) -> None:
    chat = Client_()
    await chat.seed(OrderFlow.confirming, order_id=41)
    await chat.press("order:confirm")
    world.backend.confirm_order.assert_awaited_once_with(41)


async def test_confirm_of_cancelled_order_stops(world) -> None:
    world.backend.confirm_order.side_effect = OrderCancelled("Заказ отменён — выберите заново.")
    chat = Client_()
    await chat.seed(OrderFlow.confirming, order_id=41)
    await chat.press("order:confirm:41")
    world.pay.assert_not_awaited()
    assert "Заказ отменён — выберите заново." in world.sent
    assert await chat.state() is None


async def test_confirm_when_backend_down_still_continues(world) -> None:
    world.backend.confirm_order.side_effect = RuntimeError("timeout")
    chat = Client_()
    await chat.seed(OrderFlow.confirming, order_id=41)
    await chat.press("order:confirm:41")
    world.pay.assert_awaited_once_with(41)  # ссылка оплаты сама подтвердит черновик


async def test_back_cancels_draft_in_backend(world) -> None:
    chat = Client_()
    await chat.seed(OrderFlow.confirming, order_id=41)
    await chat.press("order:cancel:41")
    world.backend.cancel_draft.assert_awaited_once_with(41)
    assert "Заказ #41 отменён. Вы в главном меню." in world.sent
    assert await chat.state() is None


async def test_back_on_old_message_cancels_that_order_only(world) -> None:
    chat = Client_()
    await chat.seed(OrderFlow.confirming, order_id=42)  # в диалоге сейчас другой заказ
    await chat.press("order:cancel:41")
    world.backend.cancel_draft.assert_awaited_once_with(41)
    assert await chat.state() == OrderFlow.confirming.state  # текущий заказ не сбросили


async def test_back_after_confirm_does_not_lie(world) -> None:
    world.backend.cancel_draft.return_value = False
    chat = Client_()
    await chat.seed(OrderFlow.waiting_materials, order_id=41)
    await chat.press("order:cancel:41")
    assert any("уже подтверждён" in t for t in world.sent)
    assert not any("отменён." in t for t in world.sent)
    assert await chat.state() == OrderFlow.waiting_materials.state


async def test_foreign_order_number_is_refused(world) -> None:
    chat = Client_()
    await chat.seed(None)
    await chat.press("order:cancel:999")
    world.backend.cancel_draft.assert_not_awaited()
    assert world.alerts == ["Этот заказ уже не в работе"]
