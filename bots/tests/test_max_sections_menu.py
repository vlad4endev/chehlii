"""MAX: разделы меню отвечают с одной кнопкой «Меню», а не с полным меню."""

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

os.environ.setdefault("TG_BOT_TOKEN", "123456:test")

from maxapi.types import MessageCallback

from bots.max import handlers, keyboards
from bots.max.promo_guard import leaves_promo_mode


def _event(payload: str = "x") -> SimpleNamespace:
    """Достаточно для хендлеров разделов: они только отвечают и читают id пользователя."""
    return SimpleNamespace(
        answer=AsyncMock(),
        bot=SimpleNamespace(),
        callback=SimpleNamespace(payload=payload, user=SimpleNamespace(user_id=1)),
    )


def _payloads(attachments) -> list[str | None]:
    return [
        getattr(b, "payload", None)
        for row in attachments[0].payload.buttons
        for b in row
    ]


@pytest.fixture(autouse=True)
def stubs(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    backend = SimpleNamespace(
        upsert_client=AsyncMock(
            return_value={"id": 1, "total_discount": 5, "master_code": "X"}
        ),
        client_orders=AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(handlers, "backend", backend)
    monkeypatch.setattr(handlers, "_bot_identity", lambda bot: (None, None))
    replace = AsyncMock()
    monkeypatch.setattr(handlers, "_replace", replace)
    return replace


async def test_orders_section_without_orders_has_only_menu_button(stubs: AsyncMock) -> None:
    await handlers.on_orders(_event(keyboards.CB_PAYMENTS), SimpleNamespace())
    assert _payloads(stubs.await_args.args[2]) == [keyboards.CB_MENU]
    handlers.backend.client_orders.assert_awaited_with(1, scope="active")


async def test_orders_section_shows_resume_button_per_order(stubs: AsyncMock) -> None:
    handlers.backend.client_orders.return_value = [
        {"id": 12, "status": "prepayment_issued", "case_name": "Кастом"},
        {"id": 9, "status": "mockup_sent", "case_name": "Чёрный"},
    ]
    await handlers.on_orders(_event(keyboards.CB_PAYMENTS), SimpleNamespace())
    text = stubs.await_args.args[1]
    assert "#12 · Кастом — ждёт оплату" in text
    assert "#9 · Чёрный — макет ждёт вашего ответа" in text
    assert _payloads(stubs.await_args.args[2]) == ["resume:12", "resume:9", keyboards.CB_MENU]


async def test_discount_section_has_only_menu_button(stubs: AsyncMock) -> None:
    await handlers.on_discount(
        _event(keyboards.CB_DISCOUNT), SimpleNamespace(set_state=AsyncMock())
    )
    assert _payloads(stubs.await_args.args[2]) == [keyboards.CB_MENU]


async def test_deliveries_without_pending_has_only_menu_button(
    stubs: AsyncMock,
) -> None:
    await handlers.on_deliveries(_event(keyboards.CB_DELIVERIES), SimpleNamespace())
    assert _payloads(stubs.await_args.args[2]) == [keyboards.CB_MENU]


async def test_menu_button_brings_back_full_menu(stubs: AsyncMock) -> None:
    await handlers.on_menu(_event(keyboards.CB_MENU), SimpleNamespace())
    payloads = _payloads(stubs.await_args.args[2])
    assert {
        keyboards.CB_DISCOUNT,
        keyboards.CB_PAYMENTS,
        keyboards.CB_DELIVERIES,
        keyboards.CB_HELP,
    } <= set(payloads)
    assert keyboards.CB_MENU not in payloads


def test_menu_button_leaves_promo_mode() -> None:
    event = MessageCallback.model_construct(
        callback=SimpleNamespace(payload=keyboards.CB_MENU)
    )
    assert leaves_promo_mode(event)
