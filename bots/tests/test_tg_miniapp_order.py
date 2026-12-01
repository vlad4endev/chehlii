"""Telegram: заказ из мини-приложения приходит deep-link'ом /start order_<id>.

Баг клиента: «Выбрать для заказа» в мини-приложении ничего не делала — sendData работает
только при запуске с кнопки клавиатуры. Теперь заказ создаёт backend, бот подхватывает его по id.
"""

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

os.environ.setdefault("TG_BOT_TOKEN", "123456:test")

from bots.tg import handlers
from bots.tg.states import OrderFlow

ORDER = {
    "id": 77,
    "is_custom": False,
    "case_name": "Минимал",
    "model_name": "iPhone 17",
    "client_price": 1000,
}


class FakeState:
    def __init__(self, data: dict | None = None) -> None:
        self.data = dict(data or {})
        self.current = None

    async def get_data(self) -> dict:
        return dict(self.data)

    async def update_data(self, **kwargs) -> None:
        self.data.update(kwargs)

    async def get_state(self):
        return self.current

    async def set_state(self, value) -> None:
        self.current = value

    async def clear(self) -> None:
        self.data.clear()
        self.current = None


def _msg(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        text=text,
        answer=AsyncMock(),
        from_user=SimpleNamespace(id=1, username="client", full_name="Client"),
    )


@pytest.fixture
def backend_mock(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    b = SimpleNamespace(
        get_order=AsyncMock(return_value=ORDER),
        mark_journey=AsyncMock(),
        upsert_client=AsyncMock(return_value={"id": 5, "phone": "+79001234567"}),
    )
    monkeypatch.setattr(handlers, "backend", b)
    return b


async def test_start_with_order_shows_confirmation(
    monkeypatch: pytest.MonkeyPatch, backend_mock: SimpleNamespace
) -> None:
    monkeypatch.setattr(handlers, "_client", AsyncMock(return_value={"id": 5, "phone": "+79001234567"}))
    msg, state = _msg("/start order_77"), FakeState()
    await handlers.on_start(msg, state)
    backend_mock.get_order.assert_awaited_once_with(77)
    assert state.current == OrderFlow.confirming
    assert state.data["order_id"] == 77
    assert "Заказ #77" in msg.answer.await_args.args[0]


async def test_start_with_order_without_phone_asks_contact(
    monkeypatch: pytest.MonkeyPatch, backend_mock: SimpleNamespace
) -> None:
    monkeypatch.setattr(handlers, "_client", AsyncMock(return_value={"id": 5, "phone": None}))
    msg, state = _msg("/start order_77"), FakeState()
    await handlers.on_start(msg, state)
    assert state.current == OrderFlow.waiting_contact
    assert state.data["pending_order_id"] == 77


async def test_phone_after_miniapp_order_shows_confirmation(backend_mock: SimpleNamespace) -> None:
    msg, state = _msg("x"), FakeState({"pending_order_id": 77})
    await handlers._apply_phone(msg, state, "+79001234567")
    assert state.current == OrderFlow.confirming
    assert state.data["order_id"] == 77
    assert state.data["pending_order_id"] is None


async def test_start_with_missing_order_says_so(
    monkeypatch: pytest.MonkeyPatch, backend_mock: SimpleNamespace
) -> None:
    backend_mock.get_order = AsyncMock(side_effect=RuntimeError("404"))
    monkeypatch.setattr(handlers, "_client", AsyncMock(return_value={"id": 5, "phone": "+7"}))
    msg, state = _msg("/start order_999"), FakeState()
    await handlers.on_start(msg, state)
    assert "Не нашли заказ" in msg.answer.await_args.args[0]
    assert state.current is None


async def test_payment_return_restores_catalog_button(
    monkeypatch: pytest.MonkeyPatch, backend_mock: SimpleNamespace
) -> None:
    """После оплаты клавиатура с «Каталог» (WebApp) должна вернуться — иначе клиент
    открывает мини-приложение не с кнопки клавиатуры."""
    backend_mock.sync_payment = AsyncMock(return_value={"status": "paid"})
    msg = _msg("/start pay_9")
    await handlers._resume_after_pay(msg, 9)
    assert msg.answer.await_args.kwargs["reply_markup"] is not None


def test_catalog_button_url_carries_cache_buster(monkeypatch: pytest.MonkeyPatch) -> None:
    from bots.tg import keyboards

    monkeypatch.setattr(keyboards.settings, "webapp_url", "https://example.ru")
    kb = keyboards.main_menu_kb()
    url = kb.keyboard[0][0].web_app.url
    assert url == f"https://example.ru?v={keyboards.WEBAPP_CACHE_BUSTER}"
    assert keyboards.webapp_launch_url("https://x.ru/?a=1").endswith(f"&v={keyboards.WEBAPP_CACHE_BUSTER}")
