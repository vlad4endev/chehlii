"""Outer middleware MAX: правка текста в CRM попадает в следующий ответ клиенту."""

from __future__ import annotations

from typing import Any

from maxapi.filters.middleware import BaseMiddleware, HandlerCallable

from bots.core.texts import texts


class TextsRefreshMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: HandlerCallable,
        event_object: Any,
        data: dict[str, Any],
    ) -> Any:
        await texts.ensure_fresh()
        return await handler(event_object, data)
