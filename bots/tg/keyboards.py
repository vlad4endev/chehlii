"""Клавиатуры Telegram-бота."""

from __future__ import annotations

from collections.abc import Sequence

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from bots.core import delivery, draft, resume
from bots.core.config import settings
from bots.core.payments import PayButton

# Тексты кнопок главного меню (по ним же ловим нажатия).
BTN_CATALOG = "🛍 Каталог чехлов"
BTN_HELP = "🙋 Позвать человека"
BTN_DISCOUNT = "🎁 Моя скидочная программа"
BTN_ORDERS = "📋 Мои заказы"
# Старая кнопка: у вернувшихся клиентов reply-клавиатура со «Мои оплаты» живёт до
# следующего меню — её нажатие обрабатываем так же, как «Мои заказы».
BTN_PAYMENTS = "💳 Мои оплаты"
BTN_DELIVERIES = "📦 Мои доставки"
BTN_PHONE_MANUAL = "✏️ Ввести другой номер"


def contact_kb(*, manual: bool = True) -> ReplyKeyboardMarkup:
    """Запрос телефона. manual=True добавляет ввод другого номера вручную —
    номер аккаунта Telegram бывает не тем, на который заказывают."""
    rows = [[KeyboardButton(text="📱 Поделиться контактом", request_contact=True)]]
    if manual:
        rows.append([KeyboardButton(text=BTN_PHONE_MANUAL)])
    rows.append([KeyboardButton(text=BTN_HELP)])
    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        one_time_keyboard=True,
    )


# Версия мини-приложения в URL кнопки «Каталог»: новый URL обходит копию, которую WebView
# Telegram закэшировал у вернувшихся клиентов. Меняйте при выкладке, ломающей совместимость.
WEBAPP_CACHE_BUSTER = "2"


def webapp_launch_url(base: str) -> str:
    return f"{base}{'&' if '?' in base else '?'}v={WEBAPP_CACHE_BUSTER}"


def main_menu_kb() -> ReplyKeyboardMarkup:
    # Каталог — WebApp-кнопка (только по HTTPS). Иначе обычная кнопка + пояснение.
    https = settings.webapp_url and settings.webapp_url.startswith("https://")
    catalog_btn = (
        KeyboardButton(text=BTN_CATALOG, web_app=WebAppInfo(url=webapp_launch_url(settings.webapp_url)))
        if https
        else KeyboardButton(text=BTN_CATALOG)
    )
    return ReplyKeyboardMarkup(
        keyboard=[
            [catalog_btn],
            [KeyboardButton(text=BTN_DISCOUNT)],
            [KeyboardButton(text=BTN_ORDERS), KeyboardButton(text=BTN_DELIVERIES)],
            [KeyboardButton(text=BTN_HELP)],
        ],
        resize_keyboard=True,
    )


def phone_confirm_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Да, верно", callback_data="phone:ok"),
                InlineKeyboardButton(text="✏️ Ввести заново", callback_data="phone:retry"),
            ]
        ]
    )


def confirm_kb(order_id: int | None = None) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Подтвердить", callback_data=draft.confirm_data(order_id)
                ),
                InlineKeyboardButton(text="❌ Отменить", callback_data=draft.cancel_data(order_id)),
            ]
        ]
    )


def pay_kb(buttons: Sequence[PayButton]) -> InlineKeyboardMarkup:
    """Кнопки оплаты — по одной на шлюз, каждая своей строкой. Ссылка живёт в кнопке,
    а не в тексте: иначе Telegram подтягивает превью страницы шлюза и сообщение
    выглядит мусорно."""
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=b.label, url=b.url)] for b in buttons]
    )


def mockup_kb(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"mockup:approve:{order_id}"),
                InlineKeyboardButton(text="🔄 Переделать", callback_data=f"mockup:redo:{order_id}"),
            ]
        ]
    )


def materials_files_done_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Готово, дальше", callback_data="materials:files_done")]
        ]
    )


def materials_skip_desc_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Без описания", callback_data="materials:skip_desc")]
        ]
    )


def materials_confirm_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Подтвердить", callback_data="materials:confirm"),
            ],
            [
                InlineKeyboardButton(text="🖼 Изменить фото", callback_data="materials:edit_files"),
                InlineKeyboardButton(text="✏️ Изменить описание", callback_data="materials:edit_desc"),
            ],
        ]
    )


def pick_order_kb(order_ids: list[int]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"Заказ #{oid}", callback_data=f"order:pick:{oid}")]
            for oid in order_ids[:8]
        ]
    )


def delivery_service_kb(order_id: int, services: list[str]) -> InlineKeyboardMarkup:
    labels = {"cdek": "СДЭК", "yandex": "Яндекс Доставка", "ozon": "Ozon Доставка"}
    rows = [
        [
            InlineKeyboardButton(
                text=labels.get(s, s),
                callback_data=f"dlv:svc:{order_id}:{s}",
            )
        ]
        for s in services
        if s in labels
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def delivery_mode_kb(order_id: int, service: str | None = None) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text="📦 Пункт выдачи",
                callback_data=f"dlv:pvz:{order_id}",
            ),
        ]
    ]
    if service != "ozon":
        rows[0].append(
            InlineKeyboardButton(
                text="🚚 Курьер до двери",
                callback_data=f"dlv:door:{order_id}",
            )
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def location_request_kb() -> ReplyKeyboardMarkup:
    """Кнопка «Отправить геопозицию» — ближайшие ПВЗ без ввода адреса.

    Inline-кнопки так не умеют: запрос геопозиции есть только у reply-клавиатуры.
    После поиска возвращаем главное меню (см. handlers._search_points).
    """
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=delivery.BTN_LOCATION, request_location=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
        input_field_placeholder="Или напишите город и улицу",
    )


def delivery_points_kb(
    order_id: int, points: list[dict], service: str | None = None
) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=str(i + 1), callback_data=f"dlv:n:{order_id}:{i}")]
        for i in range(len(points))
    ]
    if service != "ozon":
        rows.append(
            [
                InlineKeyboardButton(
                    text="🚚 Курьер до двери",
                    callback_data=f"dlv:door:{order_id}",
                ),
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def delivery_start_kb(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📦 Оформить доставку", callback_data=f"dlv:go:{order_id}")]
        ]
    )


def delivery_orders_kb(orders: list[dict]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"#{o['id']} оформить доставку",
                    callback_data=f"dlv:go:{o['id']}",
                )
            ]
            for o in orders[:5]
        ]
    )


def resume_kb(orders: list[dict]) -> InlineKeyboardMarkup:
    """«▶️ Продолжить заказ #N» — по кнопке на каждый незавершённый заказ."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=resume.button_label(o), callback_data=f"{resume.CB_PREFIX}{o['id']}"
                )
            ]
            for o in orders[: resume.MAX_BUTTONS]
        ]
    )
