"""Порядок подключения outer middleware Telegram-бота (общий для запуска и тестов)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware, Dispatcher
from aiogram.types import TelegramObject

from bots.core.texts import texts
from bots.tg import handlers
from bots.tg.human_chat import HumanChatGuard, HumanChatReset
from bots.tg.pending_fsm import PendingFsmMiddleware
from bots.tg.promo_guard import PromoStateGuard


class TextsRefreshMiddleware(BaseMiddleware):
    """Правка текста в CRM должна попасть в следующий ответ клиенту."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        await texts.ensure_fresh()
        return await handler(event, data)


def install(dp: Dispatcher) -> None:
    """Сначала свежие тексты из CRM, затем FSM из админки и выход из режимов."""
    refresh = TextsRefreshMiddleware()
    dp.message.outer_middleware(refresh)
    dp.callback_query.outer_middleware(refresh)
    dp.message.outer_middleware(PendingFsmMiddleware())
    dp.message.outer_middleware(PromoStateGuard())
    dp.message.outer_middleware(HumanChatGuard(handlers.relay_human_chat))
    dp.callback_query.outer_middleware(HumanChatReset())
