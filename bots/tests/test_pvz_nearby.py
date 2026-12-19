"""Ближайшие ПВЗ: кнопка геопозиции (Telegram и MAX) и тексты списка."""

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

os.environ.setdefault("TG_BOT_TOKEN", "123456:test")

from aiogram.types import ReplyKeyboardMarkup
from maxapi.types import RequestGeoLocationButton

from bots.core import delivery
from bots.max import handlers as max_handlers
from bots.max import keyboards as max_keyboards
from bots.max.states import OrderFlow as MaxFlow
from bots.tg import handlers as tg_handlers
from bots.tg.states import OrderFlow as TgFlow

NEAR = [
    {"id": "p1", "address": "Москва, Большая Никитская, 22", "distance_km": 0.34},
    {"id": "p2", "address": "Москва, Тверская, 7", "distance_km": 1.26},
]


class FakeState:
    def __init__(self, data: dict | None = None, state=None) -> None:
        self.data = dict(data or {})
        self.state = state

    async def get_data(self) -> dict:
        return dict(self.data)

    async def update_data(self, **kwargs) -> dict:
        self.data.update(kwargs)
        return dict(self.data)

    async def set_state(self, state) -> None:
        self.state = state

    async def clear(self) -> None:
        self.data.clear()
        self.state = None


@pytest.fixture
def yandex(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    async def resolve(stored):
        return stored or "yandex"

    monkeypatch.setattr(delivery, "resolve_service", resolve)
    search = AsyncMock(return_value=NEAR)
    monkeypatch.setattr(delivery, "pickup_points", search)
    return search


# ── Тексты ────────────────────────────────────────────
def test_points_text_near_me_shows_distance() -> None:
    text = delivery.points_text(None, NEAR, "yandex")
    assert text.startswith("Ближайшие к вам пункты выдачи Яндекс Доставка")
    assert "1. Москва, Большая Никитская, 22 — 340 м" in text
    assert "2. Москва, Тверская, 7 — 1,3 км" in text


def test_points_text_by_city_without_distance_unchanged() -> None:
    text = delivery.points_text("Казань", [{"id": "x", "address": "Казань, Баумана 1"}], "cdek")
    assert text == "Пункты выдачи СДЭК в «Казань». Нажмите номер:\n1. Казань, Баумана 1"


def test_only_yandex_offers_location() -> None:
    assert delivery.supports_nearby("yandex")
    assert not delivery.supports_nearby("cdek")
    assert not delivery.supports_nearby("ozon")
    assert delivery.BTN_LOCATION in delivery.pvz_prompt("yandex")
    assert delivery.BTN_LOCATION not in delivery.pvz_prompt("cdek")


# ── Telegram ──────────────────────────────────────────
def _tg_msg(text: str | None = None, location=None) -> SimpleNamespace:
    return SimpleNamespace(text=text, location=location, answer=AsyncMock())


async def test_tg_pvz_button_offers_location_keyboard(monkeypatch, yandex) -> None:
    monkeypatch.setattr(
        tg_handlers.backend, "upsert_client", AsyncMock(return_value={"phone": "+79001234567"})
    )
    cb = SimpleNamespace(
        data="dlv:pvz:5",
        from_user=SimpleNamespace(id=1, username="c", full_name="C"),
        answer=AsyncMock(),
        message=SimpleNamespace(answer=AsyncMock()),
    )
    state = FakeState({"delivery_service": "yandex"})
    await tg_handlers.on_delivery_cb(cb, state)
    kb = cb.message.answer.await_args.kwargs["reply_markup"]
    assert isinstance(kb, ReplyKeyboardMarkup)
    assert kb.keyboard[0][0].request_location is True
    assert state.state == TgFlow.delivery_city
    assert state.data["location_kb"] is True


async def test_tg_location_lists_nearest_points_and_restores_menu(yandex) -> None:
    state = FakeState(
        {"order_id": 5, "delivery_mode": "pvz", "delivery_service": "yandex", "location_kb": True},
        TgFlow.delivery_city,
    )
    msg = _tg_msg(location=SimpleNamespace(latitude=55.7568, longitude=37.6004))
    await tg_handlers.on_delivery_location(msg, state)
    yandex.assert_awaited_once_with(None, "yandex", latitude=55.7568, longitude=37.6004)
    first, last = msg.answer.await_args_list[0], msg.answer.await_args_list[-1]
    assert first.args[0] == delivery.SEARCHING_TEXT
    menu = first.kwargs["reply_markup"]
    assert isinstance(menu, ReplyKeyboardMarkup)
    assert not any(b.request_location for row in menu.keyboard for b in row)
    assert last.args[0].startswith("Ближайшие к вам")
    assert state.state == TgFlow.delivery_pvz
    assert state.data["delivery_points"] == NEAR


async def test_tg_nothing_nearby_asks_city_then_uses_location(yandex) -> None:
    yandex.return_value = []
    state = FakeState(
        {"order_id": 5, "delivery_mode": "pvz", "delivery_service": "yandex"},
        TgFlow.delivery_city,
    )
    msg = _tg_msg(location=SimpleNamespace(latitude=55.75, longitude=37.6))
    await tg_handlers.on_delivery_location(msg, state)
    assert "Напишите город" in msg.answer.await_args.args[0]
    assert state.data["delivery_origin"] == {"lat": 55.75, "lon": 37.6}

    yandex.return_value = NEAR
    await tg_handlers.on_delivery_city(_tg_msg("Москва"), state)
    yandex.assert_awaited_with("Москва", "yandex", latitude=55.75, longitude=37.6)
    assert state.data["delivery_origin"] is None
    assert state.state == TgFlow.delivery_pvz


async def test_tg_location_for_courier_is_not_searched(yandex) -> None:
    state = FakeState({"order_id": 5, "delivery_mode": "door", "delivery_service": "yandex"})
    msg = _tg_msg(location=SimpleNamespace(latitude=55.75, longitude=37.6))
    await tg_handlers.on_delivery_location(msg, state)
    yandex.assert_not_awaited()
    assert "курьера" in msg.answer.await_args.args[0]


# ── MAX ───────────────────────────────────────────────
def test_max_pvz_prompt_keyboard_has_geo_button() -> None:
    kb = max_keyboards.location_request_kb(5)
    buttons = [b for row in kb.payload.buttons for b in row]
    assert isinstance(buttons[0], RequestGeoLocationButton)
    assert buttons[0].text == delivery.BTN_LOCATION


def _max_event(text: str = "", attachments=None) -> SimpleNamespace:
    bot = SimpleNamespace(send_message=AsyncMock())
    message = SimpleNamespace(
        body=SimpleNamespace(text=text, attachments=attachments or []),
        recipient=SimpleNamespace(chat_id=77),
        answer=AsyncMock(),
    )
    return SimpleNamespace(bot=bot, message=message)


async def test_max_location_attachment_lists_nearest_points(yandex) -> None:
    ctx = FakeState({"order_id": 5, "delivery_mode": "pvz", "delivery_service": "yandex"})
    geo = SimpleNamespace(type="location", latitude=55.7568, longitude=37.6004, payload=None)
    event = _max_event(attachments=[geo])
    await max_handlers.on_delivery_city(event, ctx)
    yandex.assert_awaited_once_with(None, "yandex", latitude=55.7568, longitude=37.6004)
    assert event.message.answer.await_args.args[0] == delivery.SEARCHING_TEXT
    sent = event.bot.send_message.await_args.kwargs
    assert sent["text"].startswith("Ближайшие к вам")
    assert ctx.state == MaxFlow.delivery_pvz


async def test_max_location_after_list_searches_again(yandex) -> None:
    ctx = FakeState(
        {"order_id": 5, "delivery_mode": "pvz", "delivery_service": "yandex", "delivery_points": NEAR},
        MaxFlow.delivery_pvz,
    )
    geo = SimpleNamespace(type="location", latitude=55.0, longitude=37.0, payload=None)
    await max_handlers.on_delivery_pvz_text(_max_event(attachments=[geo]), ctx)
    yandex.assert_awaited_once_with(None, "yandex", latitude=55.0, longitude=37.0)
