"""Заказы (AdminUI). Доступ — обе роли, но финансовые поля скрыты от Дизайнера
на уровне сериализации (ТЗ). Смена статусов — через машину состояний с ролевыми
ограничениями. Выгрузка в Excel — только Админ.
"""

from __future__ import annotations

import io
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.admin.deps import AdminOnly, CurrentAdmin, OrderEditor, is_admin
from app.core.database import get_session
from app.enums import AdminRole, CaseBranch, Channel, OrderStatus, PaymentStatus
from app.models.admin_user import AdminUser
from app.models.catalog import CaseType
from app.models.client import Client
from app.models.messaging import BotMessage, OutboundMessage
from app.models.order import Order, OrderStatusHistory
from app.services import (
    cdek,
    cdek_checkout,
    media,
    media_assets,
    ozon_delivery,
    pricing,
    shipping_info,
    shipping_sync,
    stock,
    yandex_delivery,
    yandex_disk,
)
from app.services import order_state_machine as fsm
from app.services.order_drafts import not_draft
from app.services.order_status_notify import (
    MOCKUP_STATUSES,
    NotifyResult,
    notify_after_manual_status,
)
from app.services.payment_reminders import arm_payment_timer
from app.services.stock_pending import is_awaiting_deduction

router = APIRouter()

# Статусы, которые Дизайнер может ставить вручную (ТЗ).
DESIGNER_STATUSES = {
    OrderStatus.HANDED_TO_DESIGN,
    OrderStatus.DESIGN_IN_PROGRESS,
    OrderStatus.CANCELLED,
}

STATUS_LABELS: dict[str, str] = {
    "case_type_selected": "Выбран тип чехла",
    "model_selected": "Выбрана модель",
    "case_confirmed": "Согласован чехол",
    "materials_submitted": "Отправка материала",
    "prepayment_issued": "Предоплата выставлена",
    "prepayment_paid": "Предоплата прошла",
    "handed_to_design": "Передан в дизайн",
    "design_in_progress": "Дизайн в процессе",
    "mockup_sent": "Отправка макета",
    "mockup_approval": "Согласование макета",
    "mockup_revision": "Пересогласование макета",
    "postpayment_issued": "Постоплата выставлена",
    "postpayment_paid": "Постоплата прошла",
    "cancelled": "Отменён",
    "draft_cancelled": "Черновик отменён клиентом",
    "delivery_service_selection": "Выбор службы доставки",
    "delivery_address_selection": "Выбор адреса",
    "delivery_payment": "Оплата доставки",
    "shipped": "Заказ отправлен",
    "delivered": "Заказ получен",
    "review_offered": "Предложение об отзыве",
    "review_received": "Отзыв получен",
}


class OrderRow(BaseModel):
    id: int
    created_at: datetime
    channel: Channel
    client_name: str | None
    client_phone: str | None
    case_name: str | None
    model_name: str | None
    case_photo_url: str | None  # фото чехла: под модель → обложка типа
    is_custom: bool | None
    is_test: bool = False
    branch: CaseBranch | None
    status: OrderStatus
    status_label: str
    payment_status: PaymentStatus | None
    final_price: float | None  # None для Дизайнера
    # Оплачен, а склад не списан (не хватало остатка) — подсказка на складе и в списке.
    stock_pending: bool = False


class StatusOption(BaseModel):
    value: OrderStatus
    label: str


class StatusEvent(BaseModel):
    status: OrderStatus
    status_label: str
    changed_by: str | None
    trigger: str | None
    created_at: datetime


class OrderDetail(OrderRow):
    materials_text: str | None
    materials_files: list | None
    custom_text: str | None
    mockup_url: str | None
    mockup_disk_url: str | None
    delivery_service: str | None
    delivery_service_label: str | None = None
    delivery_mode: str | None = None  # pvz | door
    delivery_point_id: str | None = None
    delivery_address: str | None
    tracking_code: str | None
    tracking_url: str | None = None
    # Статус у службы после POST …/delivery/sync (иначе null).
    carrier_status: str | None = None
    carrier_status_name: str | None = None
    # Можно создать заявку в службе (адрес есть, трека ещё нет).
    can_create_shipment: bool = False
    # Финансы — None для Дизайнера
    cost: float | None
    margin: float | None
    total_discount: float | None
    delivery_cost: float | None
    allowed_next: list[StatusOption]
    history: list[StatusEvent]
    # Заполняется при PATCH status: ушёл ли сценарий клиенту.
    client_notified: bool = False
    notify_code: str | None = None


def order_value(o: Order) -> float:
    """Стоимость заказа со скидкой + доставка. Считается из зафиксированных при
    оформлении cost/margin/discount (order.final_price в БД не хранится)."""
    return float(
        pricing.compute(
            o.cost or 0,
            o.margin or 0,
            float(o.total_discount or 0),
            float(o.delivery_cost or 0),
        ).final_price
    )


def _case_photo(case: CaseType | None, model_name: str | None) -> str | None:
    """Фото чехла для заказа: под конкретную модель iPhone → обложка типа."""
    if case is None:
        return None
    if model_name:
        for m in case.models:
            if m.model_name == model_name and m.photo_url:
                return m.photo_url
    return case.photo_url


def _row(order: Order, client: Client, case: CaseType | None, *, admin: bool) -> OrderRow:
    return OrderRow(
        id=order.id,
        created_at=order.created_at,
        channel=client.channel,
        client_name=client.nickname,
        client_phone=client.phone,
        case_name=case.name if case else None,
        model_name=order.model_name,
        case_photo_url=_case_photo(case, order.model_name),
        is_custom=case.is_custom if case else order.branch == CaseBranch.CUSTOM,
        is_test=bool(order.is_test),
        branch=order.branch,
        status=order.status,
        status_label=STATUS_LABELS.get(order.status, order.status),
        payment_status=order.payment_status,
        final_price=order_value(order) if admin else None,
        stock_pending=is_awaiting_deduction(order),
    )


# Линейный порядок статусов для ручной смены в AdminUI: двигаться можно только
# вперёд по воронке (назад нельзя). CANCELLED вне линии — предлагается отдельно
# как «завершить отменой». Авто-переходы бота/вебхуков идут через FSM отдельно.
_PIPELINE: list[OrderStatus] = [
    OrderStatus.CASE_TYPE_SELECTED,
    OrderStatus.MODEL_SELECTED,
    OrderStatus.CASE_CONFIRMED,
    OrderStatus.MATERIALS_SUBMITTED,
    OrderStatus.PREPAYMENT_ISSUED,
    OrderStatus.PREPAYMENT_PAID,
    OrderStatus.HANDED_TO_DESIGN,
    OrderStatus.DESIGN_IN_PROGRESS,
    OrderStatus.MOCKUP_SENT,
    OrderStatus.MOCKUP_APPROVAL,
    OrderStatus.MOCKUP_REVISION,
    OrderStatus.POSTPAYMENT_ISSUED,
    OrderStatus.POSTPAYMENT_PAID,
    OrderStatus.DELIVERY_SERVICE_SELECTION,
    OrderStatus.DELIVERY_ADDRESS_SELECTION,
    OrderStatus.DELIVERY_PAYMENT,
    OrderStatus.SHIPPED,
    OrderStatus.DELIVERED,
    OrderStatus.REVIEW_OFFERED,
    OrderStatus.REVIEW_RECEIVED,
]
_PIPELINE_POS = {s: i for i, s in enumerate(_PIPELINE)}
# Финальные статусы — двигаться дальше некуда.
_FINAL = {OrderStatus.CANCELLED, OrderStatus.DRAFT_CANCELLED, OrderStatus.REVIEW_RECEIVED}


def _forward_statuses(current: OrderStatus) -> list[OrderStatus]:
    """Все статусы «вперёд» по воронке от текущего (+ «Отменён»). Назад — нельзя."""
    if current in _FINAL:
        return []
    pos = _PIPELINE_POS.get(current)
    if pos is None:
        ahead = list(_PIPELINE)
    else:
        ahead = [s for s in _PIPELINE if _PIPELINE_POS[s] > pos]
    ahead.append(OrderStatus.CANCELLED)
    return ahead


def _allowed_next(order: Order, role: AdminRole) -> list[StatusOption]:
    """Статусы для обычного select. Макетные — только через «Отправить клиенту»."""
    nxt = [s for s in _forward_statuses(order.status) if s not in MOCKUP_STATUSES]
    if role == AdminRole.PRINTER:
        return []
    if role != AdminRole.ADMIN:
        nxt = [s for s in nxt if s in DESIGNER_STATUSES]
    return [StatusOption(value=s, label=STATUS_LABELS.get(s, s)) for s in nxt]


@router.get("", response_model=list[OrderRow])
async def list_orders(
    user: CurrentAdmin,
    session: Annotated[AsyncSession, Depends(get_session)],
    status_filter: Annotated[OrderStatus | None, Query(alias="status")] = None,
    channel: Channel | None = None,
    q: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[OrderRow]:
    stmt = (
        select(Order, Client, CaseType)
        .join(Client, Order.client_id == Client.id)
        .outerjoin(CaseType, Order.case_type_id == CaseType.id)
        .options(selectinload(CaseType.models))
        .where(Order.deleted_at.is_(None), not_draft())
        .order_by(Order.created_at.desc())
    )
    if status_filter:
        stmt = stmt.where(Order.status == status_filter)
    if channel:
        stmt = stmt.where(Client.channel == channel)
    if date_from:
        stmt = stmt.where(Order.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        stmt = stmt.where(Order.created_at <= datetime.combine(date_to, datetime.max.time()))
    if q:
        term = f"%{q.strip()}%"
        conds = [Client.phone.ilike(term), Client.nickname.ilike(term)]
        if q.strip().isdigit():
            conds.append(Order.id == int(q.strip()))
        stmt = stmt.where(or_(*conds))

    admin = is_admin(user)
    rows = await session.execute(stmt)
    return [_row(o, c, ct, admin=admin) for o, c, ct in rows.all()]


# Определён до /{order_id}, иначе путь "export.xlsx" перехватится параметром.
@router.get("/export.xlsx")
async def export_xlsx(
    _: AdminOnly,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> StreamingResponse:
    from openpyxl import Workbook

    rows = await session.execute(
        select(Order, Client, CaseType)
        .join(Client, Order.client_id == Client.id)
        .outerjoin(CaseType, Order.case_type_id == CaseType.id)
        .where(Order.deleted_at.is_(None), Order.is_test.is_(False), not_draft())
        .order_by(Order.id)
    )
    wb = Workbook()
    ws = wb.active
    ws.title = "Заказы"
    ws.append(
        [
            "ID",
            "Дата",
            "Канал",
            "Клиент",
            "Телефон",
            "Тип",
            "Модель",
            "Статус",
            "Себес",
            "Маржа",
            "Скидка %",
            "Доставка",
            "Итог",
            "Оплата",
        ]
    )
    for o, c, ct in rows.all():
        ws.append(
            [
                o.id,
                o.created_at.strftime("%d.%m.%Y %H:%M") if o.created_at else "",
                c.channel,
                c.nickname or "",
                c.phone or "",
                ct.name if ct else "",
                o.model_name or "",
                STATUS_LABELS.get(o.status, o.status),
                float(o.cost) if o.cost is not None else "",
                float(o.margin) if o.margin is not None else "",
                float(o.total_discount) if o.total_discount is not None else "",
                float(o.delivery_cost) if o.delivery_cost is not None else "",
                order_value(o),
                o.payment_status or "",
            ]
        )
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="orders.xlsx"'},
    )


async def _load(session: AsyncSession, order_id: int) -> tuple[Order, Client, CaseType | None]:
    # populate_existing — чтобы после смены статуса ответ содержал свежую историю,
    # а не закешированную коллекцию (expire_on_commit=False).
    order = await session.scalar(
        select(Order)
        .options(selectinload(Order.status_history))
        .where(Order.id == order_id)
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заказ не найден")
    client = await session.get(Client, order.client_id)
    case = (
        await session.scalar(
            select(CaseType)
            .options(selectinload(CaseType.models))
            .where(CaseType.id == order.case_type_id)
        )
        if order.case_type_id
        else None
    )
    return order, client, case


@router.get("/{order_id}/mockup-file")
async def mockup_file(
    order_id: int,
    _: CurrentAdmin,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Сама картинка макета для карточки заказа. <img> не умеет Bearer,
    поэтому админка качает байты с токеном. Старые заказы — yadi.sk,
    новые — /media/orders/{id}/…; если локального нет, берём копию с Диска."""
    order, _, _ = await _load(session, order_id)
    for url in (order.mockup_url, order.mockup_disk_url):
        if not url:
            continue
        got = await media.bytes_for_url(url)
        if got:
            data, mime = got
            return Response(
                content=data,
                media_type=mime,
                headers={"Cache-Control": "private, max-age=120"},
            )
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Макет не найден")


def _can_create_shipment(order: Order) -> bool:
    """Адрес выбран, служба известна, заявки ещё нет — оператор может создать отправку."""
    if order.tracking_code or not order.delivery_service:
        return False
    dest = shipping_info.destination_parts(order.delivery_address)
    return bool(dest.get("delivery_address") or dest.get("delivery_point_id"))


def _to_detail(
    order: Order,
    client: Client,
    case: CaseType | None,
    user: AdminUser,
    *,
    tracking_url_override: str | None = None,
    carrier_status: str | None = None,
    carrier_status_name: str | None = None,
) -> OrderDetail:
    admin = is_admin(user)
    base = _row(order, client, case, admin=admin)
    dest = shipping_info.destination_parts(order.delivery_address)
    history = sorted(order.status_history, key=lambda h: h.created_at)
    track_url = tracking_url_override or shipping_info.tracking_url(
        order.delivery_service, order.tracking_code
    )
    return OrderDetail(
        **base.model_dump(),
        materials_text=order.materials_text,
        materials_files=order.materials_files,
        custom_text=order.custom_text,
        mockup_url=order.mockup_url,
        mockup_disk_url=order.mockup_disk_url,
        delivery_service=order.delivery_service,
        delivery_service_label=shipping_info.service_label(order.delivery_service),
        delivery_mode=dest["delivery_mode"],
        delivery_point_id=dest["delivery_point_id"],
        delivery_address=dest["delivery_address"],
        tracking_code=order.tracking_code,
        tracking_url=track_url,
        carrier_status=carrier_status,
        carrier_status_name=carrier_status_name,
        can_create_shipment=_can_create_shipment(order),
        cost=float(order.cost) if admin and order.cost is not None else None,
        margin=float(order.margin) if admin and order.margin is not None else None,
        total_discount=float(order.total_discount)
        if admin and order.total_discount is not None
        else None,
        delivery_cost=float(order.delivery_cost)
        if admin and order.delivery_cost is not None
        else None,
        allowed_next=_allowed_next(order, user.role),
        history=[
            StatusEvent(
                status=h.status,
                status_label=STATUS_LABELS.get(h.status, h.status),
                changed_by=h.changed_by,
                trigger=h.trigger,
                created_at=h.created_at,
            )
            for h in history
        ],
    )


@router.get("/{order_id}", response_model=OrderDetail)
async def get_order(
    order_id: int,
    user: CurrentAdmin,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrderDetail:
    order, client, case = await _load(session, order_id)
    return _to_detail(order, client, case, user)


@router.post("/{order_id}/delivery/fulfill", response_model=OrderDetail)
async def create_shipment(
    order_id: int,
    user: AdminOnly,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrderDetail:
    """Создать заявку в службе доставки по сохранённому адресу и получить трек.

    Нужно, если авто-создание после оплаты не сработало (нет телефона, API
    службы недоступен и т.п.). Трек пишется в tracking_code.
    """
    order, client, case = await _load(session, order_id)
    if order.tracking_code:
        return _to_detail(order, client, case, user)
    if not order.delivery_service:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Служба доставки ещё не выбрана клиентом.",
        )
    if not order.delivery_address:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Адрес доставки ещё не выбран клиентом.",
        )
    created = await cdek_checkout.fulfill(session, order, client)
    if not created and not order.tracking_code:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Не удалось создать заявку: проверьте адрес, телефон клиента "
            "и настройки службы в «Интеграции».",
        )
    await session.commit()
    order, client, case = await _load(session, order_id)
    return _to_detail(order, client, case, user)


@router.post("/{order_id}/delivery/sync", response_model=OrderDetail)
async def sync_shipment(
    order_id: int,
    user: CurrentAdmin,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrderDetail:
    """Запросить у службы актуальный трек и статус; при необходимости сдвинуть заказ."""
    order, client, case = await _load(session, order_id)
    if not order.tracking_code or not order.delivery_service:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Заявка в службе ещё не создана — сначала оформите отправку.",
        )
    try:
        result = await shipping_sync.sync_tracking(session, order)
    except (
        cdek.CdekError,
        yandex_delivery.YandexDeliveryError,
        ozon_delivery.OzonDeliveryError,
    ) as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    order, client, case = await _load(session, order_id)
    return _to_detail(
        order,
        client,
        case,
        user,
        tracking_url_override=result.tracking_url,
        carrier_status=result.carrier_status,
        carrier_status_name=result.carrier_status_name,
    )


@router.get("/{order_id}/delivery/label")
async def shipment_label(
    order_id: int,
    _: CurrentAdmin,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """PDF ярлыка для склада / курьера."""
    order, _, _ = await _load(session, order_id)
    try:
        pdf = await shipping_sync.fetch_label_pdf(session, order)
    except (
        cdek.CdekError,
        yandex_delivery.YandexDeliveryError,
        ozon_delivery.OzonDeliveryError,
    ) as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="label-{order_id}.pdf"'},
    )


class StatusChangeIn(BaseModel):
    status: OrderStatus
    # Только Админ: поставить любой статус в обход правила «только вперёд» (правка ошибки).
    force: bool = False


class TestFlagIn(BaseModel):
    is_test: bool


@router.patch("/{order_id}/test", response_model=OrderDetail)
async def set_test_flag(
    order_id: int,
    payload: TestFlagIn,
    user: AdminOnly,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrderDetail:
    """Пометить заказ как тестовый — он не попадёт в обзор, популярные модели и Excel."""
    order, client, case = await _load(session, order_id)
    order.is_test = payload.is_test
    await session.commit()
    return _to_detail(order, client, case, user)


async def _record(
    session: AsyncSession,
    order: Order,
    new: OrderStatus,
    by: AdminUser,
    *,
    forced: bool = False,
    notify: bool = True,
) -> NotifyResult:
    """Сменить статус, историю и (по умолчанию) сценарий клиенту.

    `notify=False` — для загрузки макета: сообщение уходит отдельно kind=mockup.
    """
    prev = order.status
    order.status = new
    if prev != new and new in (OrderStatus.PREPAYMENT_ISSUED, OrderStatus.POSTPAYMENT_ISSUED):
        arm_payment_timer(order, restart=True)
    if prev != new:
        await stock.maybe_deduct_for_order(session, order, new)
    if new == OrderStatus.CANCELLED and prev != new:
        await stock.restore_for_order(session, order)
    trigger = f"AdminUI{' (ручная установка)' if forced else ''}: {by.full_name or by.email}"[:128]
    session.add(
        OrderStatusHistory(
            order_id=order.id,
            status=new,
            changed_by=str(by.id),
            trigger=trigger,
            created_at=datetime.now(UTC),
        )
    )
    if not notify or prev == new:
        return NotifyResult()
    return await notify_after_manual_status(session, order, prev, new)


@router.patch("/{order_id}/status", response_model=OrderDetail)
async def change_status(
    order_id: int,
    payload: StatusChangeIn,
    user: OrderEditor,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrderDetail:
    order, _, _ = await _load(session, order_id)
    if user.role != AdminRole.ADMIN and payload.status not in DESIGNER_STATUSES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Дизайнеру недоступен этот статус")
    # Обычно — только вперёд по воронке. Админ может форсировать любой статус
    # (ручная установка, напр. откат ошибочного статуса). Дизайнеру force недоступен.
    forced = payload.force and user.role == AdminRole.ADMIN
    # Макетные статусы в обычном select скрыты; вручную (force) админ может
    # поставить, но клиенту сообщение не уйдёт — только через загрузку файла.
    if not forced and payload.status in MOCKUP_STATUSES and payload.status != order.status:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Статус макета ставится при отправке файла («Отправить клиенту»), а не вручную.",
        )
    if (
        not forced
        and payload.status != order.status
        and payload.status not in _forward_statuses(order.status)
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Назад по статусам нельзя: {STATUS_LABELS.get(order.status)} → "
            f"{STATUS_LABELS.get(payload.status)}",
        )
    result = await _record(session, order, payload.status, user, forced=forced)
    await session.commit()
    detail = await get_order(order_id, user, session)
    detail.client_notified = result.notified
    detail.notify_code = result.code
    return detail


@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_order(
    order_id: int,
    _: AdminOnly,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    """Переместить заказ в корзину (мягкое удаление). Обратимо — восстановить
    можно в разделе «Корзина». Только Админ."""
    order = await session.get(Order, order_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заказ не найден")
    if order.deleted_at is None:
        order.deleted_at = datetime.now(UTC)
        await session.commit()


_MOCKUP_DEFAULT_TEXT = (
    "Дизайнер подготовил макет вашего чехла ✨\nПодтвердите — или отправьте на доработку."
)


@router.post("/{order_id}/mockup", response_model=OrderDetail)
async def upload_mockup(
    order_id: int,
    user: OrderEditor,
    session: Annotated[AsyncSession, Depends(get_session)],
    file: Annotated[UploadFile, File()],
) -> OrderDetail:
    """Дизайнер грузит макет → локальный файл и копия на Яндекс.Диск,
    статус «Отправка макета», outbox с кнопками «Подтвердить / Переделать».

    Локальный `/media/...` уходит в чат и превью админки. Ссылка Диска
    хранится отдельно — архив, без карточки yadi.sk у клиента.
    """
    order, client, _ = await _load(session, order_id)
    content = await file.read()
    if not content:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Пустой файл")
    if len(content) > media.MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Файл больше 12 МБ.")
    filename = file.filename or f"mockup_{order_id}"
    ext = media.ext_for(file.content_type, filename, allow_docs=True)
    if ext is None:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "Поддерживаются фото (JPG/PNG/WEBP/HEIC) и PDF.",
        )
    root = await media_assets.disk_root(session)
    remote = yandex_disk.design_path(root, order_id, filename)
    try:
        saved, _asset, disk_url = await media_assets.persist(
            session,
            content,
            ext=ext,
            subdir=f"orders/{order_id}",
            kind="image" if ext != "pdf" else "file",
            owner_type="order_mockup",
            owner_id=order_id,
            original_filename=filename,
            disk_remote_path=remote,
            require_disk=True,
        )
    except yandex_disk.YandexDiskError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Яндекс.Диск: {e}") from e

    order.mockup_url = saved.url
    order.mockup_disk_url = disk_url
    # Загрузка макета — штатный триггер «Отправка макета». FSM пускает только из
    # «Дизайн в процессе» / «Пересогласование»; из более ранних статусов воронки
    # всё равно двигаем вперёд (иначе кнопка в админке «ничего не делает»).
    if order.status != OrderStatus.MOCKUP_SENT and (
        fsm.can_transition(order.status, OrderStatus.MOCKUP_SENT)
        or OrderStatus.MOCKUP_SENT in _forward_statuses(order.status)
    ):
        await _record(session, order, OrderStatus.MOCKUP_SENT, user, notify=False)

    msg = await session.scalar(select(BotMessage).where(BotMessage.code == "msg_009аб"))
    session.add(
        OutboundMessage(
            client_id=client.id,
            channel=client.channel,
            channel_user_id=client.channel_user_id,
            order_id=order.id,
            kind="mockup",
            text=(msg.text if msg else _MOCKUP_DEFAULT_TEXT),
            attachment_url=saved.url,
        )
    )
    await session.commit()
    return await get_order(order_id, user, session)
