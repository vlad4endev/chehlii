"""Единая точка импорта ORM-моделей (нужна Alembic для автогенерации)."""

from app.models.admin_user import AdminUser
from app.models.base import Base
from app.models.catalog import CaseType, CaseTypeModel, Collection, IphoneModel
from app.models.client import Client
from app.models.consult import ConsultMessage, ConsultThread
from app.models.engagement import Favorite, PromoActivation, Review
from app.models.media import MediaAsset
from app.models.messaging import BotMessage, Broadcast, OutboundMessage
from app.models.order import Order, OrderStatusHistory
from app.models.payment import Payment
from app.models.settings import IntegrationSetting
from app.models.warehouse import StockComponent, StockGroup, StockMovement

__all__ = [
    "Base",
    "AdminUser",
    "CaseType",
    "CaseTypeModel",
    "Collection",
    "IphoneModel",
    "Client",
    "ConsultMessage",
    "ConsultThread",
    "Favorite",
    "PromoActivation",
    "Review",
    "MediaAsset",
    "Broadcast",
    "BotMessage",
    "OutboundMessage",
    "Order",
    "OrderStatusHistory",
    "Payment",
    "IntegrationSetting",
    "StockComponent",
    "StockGroup",
    "StockMovement",
]
