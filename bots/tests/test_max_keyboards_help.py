"""MAX: кнопка «Позвать человека» — только там, где клиент может застрять.

В MAX нет постоянной клавиатуры, поэтому кнопка кладётся в само сообщение. Она не должна
висеть на каждом шаге и тем более на экранах подтверждения; позвать человека везде можно
командой /human.
"""

import os

import pytest

os.environ.setdefault("TG_BOT_TOKEN", "123456:test")

from bots.core.payments import PayButton
from bots.max import keyboards as kb
from bots.max.keyboards import CB_HELP


def _payloads(markup) -> list[str | None]:
    return [getattr(b, "payload", None) for row in markup.payload.buttons for b in row]


def _has_help(markup) -> bool:
    return CB_HELP in _payloads(markup)


# Экраны, где помощь нужна: меню, телефон, выбор пункта выдачи, оплата.
WITH_HELP = {
    "main_menu": lambda: kb.main_menu_kb("bot", 1),
    "contact": kb.contact_kb,
    "delivery_points": lambda: kb.delivery_points_kb(7, [1, 2, 3]),
    "pay": lambda: kb.pay_kb(
        [PayButton(label="Оплатить", url="https://pay.example/1")]
    ),
}

# Подтверждения и простые шаги: кнопки помощи быть не должно.
WITHOUT_HELP = {
    "confirm_order": kb.confirm_kb,
    "phone_confirm": kb.phone_confirm_kb,
    "materials_files_done": kb.materials_files_done_kb,
    "materials_skip_desc": kb.materials_skip_desc_kb,
    "materials_confirm": kb.materials_confirm_kb,
    "mockup": lambda: kb.mockup_kb(7),
    "delivery_service": lambda: kb.delivery_service_kb(7, ["cdek", "yandex", "ozon"]),
    "delivery_mode": lambda: kb.delivery_mode_kb(7),
    "delivery_start": lambda: kb.delivery_start_kb(7),
    "delivery_orders": lambda: kb.delivery_orders_kb([{"id": 1}, {"id": 2}]),
    "pick_order": lambda: kb.pick_order_kb([1, 2]),
}


@pytest.mark.parametrize("name", sorted(WITH_HELP))
def test_help_button_stays_where_clients_get_stuck(name: str) -> None:
    assert _has_help(WITH_HELP[name]())


@pytest.mark.parametrize("name", sorted(WITHOUT_HELP))
def test_no_help_button_on_confirmation_and_simple_steps(name: str) -> None:
    assert not _has_help(WITHOUT_HELP[name]())


def test_steps_keep_their_own_buttons() -> None:
    """Убрав помощь, не потеряли основные действия экранов."""
    assert {"order:confirm", "order:cancel"} <= set(_payloads(kb.confirm_kb()))
    assert {
        "materials:confirm",
        "materials:edit_files",
        "materials:edit_desc",
        "materials:redo",
    } <= set(_payloads(kb.materials_confirm_kb()))
    assert {"mockup:approve:7", "mockup:redo:7"} <= set(_payloads(kb.mockup_kb(7)))
    assert {"dlv:pvz:7", "dlv:door:7"} <= set(_payloads(kb.delivery_mode_kb(7)))


# ── Разделы меню: одна кнопка «Меню» вместо полного меню под каждым ответом ──


def test_section_screens_have_only_menu_button() -> None:
    markup = kb.back_to_menu_kb()
    assert _payloads(markup) == [kb.CB_MENU]
    # «Меню» не сбрасывает режим «диалог с человеком» (префикс menu:) и не залипает в промокоде
    assert kb.CB_MENU.startswith("menu:")


def test_main_menu_still_has_every_section() -> None:
    payloads = set(_payloads(kb.main_menu_kb(None, None)))
    assert {
        kb.CB_CATALOG,
        kb.CB_DISCOUNT,
        kb.CB_PAYMENTS,
        kb.CB_DELIVERIES,
        kb.CB_HELP,
    } <= payloads
