"""Агрегатор роутеров API v1.

Каталог — публичный. clients/orders/bot-messages используются ботом (единый backend
обслуживает все платформы). Оплата/доставка/админка добавляются в следующих спринтах.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1.admin.router import admin_router
from app.api.v1.bot_messages import router as bot_messages_router
from app.api.v1.brand import router as brand_router
from app.api.v1.catalog import router as catalog_router
from app.api.v1.clients import router as clients_router
from app.api.v1.consult import router as consult_router
from app.api.v1.delivery import router as delivery_router
from app.api.v1.favorites import router as favorites_router
from app.api.v1.internal import require_internal
from app.api.v1.miniapp import router as miniapp_router
from app.api.v1.notify import router as notify_router
from app.api.v1.orders import router as orders_router
from app.api.v1.outbox import router as outbox_router
from app.api.v1.payments import router as payments_router
from app.api.v1.promo import router as promo_router
from app.api.v1.reviews import router as reviews_router
from app.api.v1.tg_proxy import router as tg_proxy_router
from app.api.v1.ycp import feed_router as ycp_feed_router
from app.api.v1.ycp import router as ycp_router

# Бот-только роутеры: требуют X-Internal-Token (см. internal.py).
_internal = [Depends(require_internal)]

api_router = APIRouter()
# Публичные (браузер-мини-приложение / лендинг читают): каталог, hero, отзывы.
api_router.include_router(catalog_router, prefix="/catalog", tags=["catalog"])
api_router.include_router(reviews_router, prefix="/reviews", tags=["reviews"])
api_router.include_router(favorites_router, prefix="/favorites", tags=["favorites"])
api_router.include_router(miniapp_router, prefix="/miniapp", tags=["miniapp"])
api_router.include_router(brand_router, prefix="/brand", tags=["brand"])
# Внутренние (только боты). payments/delivery смешанные — защита на уровне эндпоинтов.
api_router.include_router(
    clients_router, prefix="/clients", tags=["clients"], dependencies=_internal
)
api_router.include_router(orders_router, prefix="/orders", tags=["orders"], dependencies=_internal)
api_router.include_router(outbox_router, prefix="/outbox", tags=["outbox"], dependencies=_internal)
api_router.include_router(
    bot_messages_router, prefix="/bot-messages", tags=["bot-messages"], dependencies=_internal
)
api_router.include_router(promo_router, prefix="/promo", tags=["promo"], dependencies=_internal)
api_router.include_router(
    consult_router, prefix="/consult", tags=["consult"], dependencies=_internal
)
api_router.include_router(
    tg_proxy_router, prefix="/tg-proxy", tags=["tg-proxy"], dependencies=_internal
)
api_router.include_router(payments_router, prefix="/payments", tags=["payments"])
api_router.include_router(delivery_router, prefix="/delivery", tags=["delivery"])
# YCP: вызывает Яндекс, защита — Bearer-токен (см. ycp.py).
# Фид без токена: его забирает Яндекс Товары по ссылке из админки.
api_router.include_router(ycp_feed_router, prefix="/ycp", tags=["ycp"])
api_router.include_router(ycp_router, prefix="/ycp", tags=["ycp"])
# Внешний бот уведомлений: свой Bearer-токен (см. notify.py), только чтение.
api_router.include_router(notify_router, prefix="/notify", tags=["notify"])
api_router.include_router(admin_router, prefix="/admin")
