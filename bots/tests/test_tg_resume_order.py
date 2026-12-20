"""Telegram: клиент удалил чат и нажал /start — бот возвращает его к заказу в работе.

Баг клиента: после удаления чата /start стирал шаг сценария, а «Мои оплаты» отвечали
«Пока нет заказов», хотя заказ висел в админке на оплате. Теперь шаг восстанавливается
по статусу заказа в базе.
"""

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

os.environ.setdefault("TG_BOT_TOKEN", "123456:test")

from bots.core import payments
from bots.tests.test_tg_miniapp_order import FakeState
from bots.tg import handlers
from bots.tg.keyboards import BTN_ORDERS, BTN_PAYMENTS
from bots.tg.states import OrderFlow

CLIENT = {"id": 5, "phone": "+79001234567", "total_discount": 0}
WAITING_PAY = {"id": 77, "status": "prepayment_issued", "case_name": "Кастом"}
WAITING_MOCKUP = {"id": 78, "status": "mockup_sent", "case_name": "Кастом", "has_mockup": True}
DRAFT = {"id": 79, "status": "case_confirmed", "case_name": "Минимал"}
FULL_DRAFT = {
    "id": 79,
    "is_custom": False,
    "case_name": "Минимал",
    "model_name": "iPhone 17",
    "client_price": 1000,
}


def _msg(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        text=text,
        answer=AsyncMock(),
        from_user=SimpleNamespace(id=1, username="client", full_name="Client"),
    )


def _cb(data: str) -> SimpleNamespace:
    return SimpleNamespace(
        data=data,
        answer=AsyncMock(),
        message=_msg(""),
        from_user=SimpleNamespace(id=1, username="client", full_name="Client"),
    )


def _buttons(call) -> list[str]:
    markup = call.kwargs.get("reply_markup")
    return [b.callback_data for row in markup.inline_keyboard for b in row]


@pytest.fixture
def backend_mock(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    b = SimpleNamespace(
        upsert_client=AsyncMock(return_value=CLIENT),
        mark_journey=AsyncMock(),
        client_orders=AsyncMock(return_value=[WAITING_PAY]),
        get_order=AsyncMock(return_value=FULL_DRAFT),
        resend_mockup=AsyncMock(return_value=True),
    )
    monkeypatch.setattr(handlers, "backend", b)
    texts = SimpleNamespace(get=lambda code, **kw: code, meta=lambda code: {})
    monkeypatch.setattr(handlers, "texts", texts)
    return b


async def test_start_offers_to_continue_active_order(backend_mock: SimpleNamespace) -> None:
    msg = _msg("/start")
    await handlers.on_start(msg, FakeState())
    backend_mock.client_orders.assert_awaited_once_with(5, scope="active")
    last = msg.answer.await_args_list[-1]
    assert "#77 · Кастом — ждёт оплату" in last.args[0]
    assert _buttons(last) == ["resume:77"]


async def test_start_without_active_orders_is_plain_greeting(
    backend_mock: SimpleNamespace,
) -> None:
    backend_mock.client_orders.return_value = []
    msg = _msg("/start")
    await handlers.on_start(msg, FakeState())
    assert msg.answer.await_count == 1  # только приветствие


async def test_start_survives_backend_failure(backend_mock: SimpleNamespace) -> None:
    backend_mock.client_orders.side_effect = RuntimeError("down")
    msg = _msg("/start")
    await handlers.on_start(msg, FakeState())
    assert msg.answer.await_count == 1  # приветствие ушло, /start не упал


@pytest.mark.parametrize("button", [BTN_ORDERS, BTN_PAYMENTS])
async def test_orders_button_lists_orders_in_progress(
    backend_mock: SimpleNamespace, button: str
) -> None:
    backend_mock.client_orders.return_value = [WAITING_PAY, WAITING_MOCKUP]
    msg = _msg(button)
    await handlers.on_orders(msg, FakeState())
    call = msg.answer.await_args
    assert "Ваши заказы в работе" in call.args[0]
    assert _buttons(call) == ["resume:77", "resume:78"]


async def test_resume_unpaid_order_resends_payment(
    monkeypatch: pytest.MonkeyPatch, backend_mock: SimpleNamespace
) -> None:
    block = payments.PayBlock("💳 Предоплата — 500 ₽", [payments.PayButton("💳 Оплатить", "u")])
    pay = AsyncMock(return_value=block)
    monkeypatch.setattr(handlers.payments, "block", pay)
    cb = _cb("resume:77")
    await handlers.on_resume(cb, FakeState())
    pay.assert_awaited_once_with(77, "prepayment")
    text = cb.message.answer.await_args.args[0]
    assert "Заказ #77" in text and "Предоплата — 500 ₽" in text


async def test_resume_mockup_asks_backend_to_resend(backend_mock: SimpleNamespace) -> None:
    backend_mock.client_orders.return_value = [WAITING_MOCKUP]
    cb = _cb("resume:78")
    await handlers.on_resume(cb, FakeState())
    backend_mock.resend_mockup.assert_awaited_once_with(78)
    assert "отправляем макет ещё раз" in cb.message.answer.await_args.args[0]


async def test_resume_mockup_failure_points_to_manager(backend_mock: SimpleNamespace) -> None:
    backend_mock.client_orders.return_value = [WAITING_MOCKUP]
    backend_mock.resend_mockup.return_value = False
    cb = _cb("resume:78")
    await handlers.on_resume(cb, FakeState())
    assert "Позвать человека" in cb.message.answer.await_args.args[0]


async def test_resume_draft_restores_confirmation_step(backend_mock: SimpleNamespace) -> None:
    backend_mock.client_orders.return_value = [DRAFT]
    cb, state = _cb("resume:79"), FakeState()
    await handlers.on_resume(cb, state)
    assert state.current == OrderFlow.confirming
    assert state.data["order_id"] == 79


async def test_resume_foreign_or_finished_order_is_refused(
    backend_mock: SimpleNamespace,
) -> None:
    cb = _cb("resume:999")  # не в списке активных заказов этого клиента
    await handlers.on_resume(cb, FakeState())
    cb.answer.assert_awaited_once()
    assert cb.answer.await_args.kwargs.get("show_alert") is True
    cb.message.answer.assert_not_awaited()
    backend_mock.get_order.assert_not_awaited()
