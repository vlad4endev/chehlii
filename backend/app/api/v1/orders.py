"""Заказы: создание из выбора в мини-приложении и приём имени/материалов от клиента.

Цена считается со скидкой конкретного клиента (ТЗ 3.1.3). История статусов пишется
при каждом переходе. Оплата/доставка — отдельные спринты (после выбора шлюза).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.enums import CaseBranch, OrderStatus
from app.models.catalog import CaseType
from app.models.client import Client
from app.models.messaging import BotMessage, OutboundMessage
from app.models.order import Order, OrderStatusHistory
from app.services import media, media_assets, pricing, warehouse, yandex_disk
from app.services.order_drafts import is_draft
from app.services.payment_reminders import arm_payment_timer

router = APIRouter()


class OrderCreateIn(BaseModel):
    client_id: int
    case_type_id: int
    branch: CaseBranch
    model_name: str


class OrderUpdateIn(BaseModel):
    custom_text: str | None = None
    materials_text: str | None = None
    materials_files: list | None = None


class MockupResponseIn(BaseModel):
    approved: bool  # True — «Подтвердить», False — «Переделать»


class OrderOut(BaseModel):
    id: int
    status: OrderStatus
    branch: CaseBranch | None
    model_name: str | None
    case_name: str
    is_custom: bool
    base_price: float
    total_discount: float
    client_price: float  # цена со скидкой клиента
    delivery_service: str | None = None
    delivery_address: str | None = None
    delivery_cost: float | None = None
    tracking_code: str | None = None


async def _record_status(
    session: AsyncSession, order: Order, status: OrderStatus, trigger: str
) -> None:
    order.status = status
    session.add(
        OrderStatusHistory(
            order_id=order.id,
            status=status,
            changed_by="system",
            trigger=trigger,
            created_at=datetime.now(UTC),
        )
    )


async def _to_out(session: AsyncSession, order: Order) -> OrderOut:
    ct = await session.get(CaseType, order.case_type_id)
    disc = float(order.total_discount or 0)
    breakdown = pricing.compute(order.cost or 0, order.margin or 0, disc)
    return OrderOut(
        id=order.id,
        status=order.status,
        branch=order.branch,
        model_name=order.model_name,
        case_name=ct.name if ct else "",
        is_custom=ct.is_custom if ct else False,
        base_price=float(breakdown.case_price),
        total_discount=disc,
        client_price=float(breakdown.price_with_discount),
        delivery_service=order.delivery_service,
        delivery_address=order.delivery_address,
        delivery_cost=float(order.delivery_cost) if order.delivery_cost is not None else None,
        tracking_code=order.tracking_code,
    )


@router.get("/{order_id}", response_model=OrderOut)
async def get_order(
    order_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrderOut:
    # Нужен ботам (MAX без sendData): мини-приложение создаёт заказ, бот получает
    # его по id из deep-link и показывает подтверждение.
    order = await session.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    return await _to_out(session, order)


@router.post("", response_model=OrderOut)
async def create_order(
    payload: OrderCreateIn,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrderOut:
    ct = await session.get(CaseType, payload.case_type_id)
    if ct is None:
        raise HTTPException(status_code=404, detail="Тип чехла не найден")
    client = await session.get(Client, payload.client_id)
    if client is None:
        raise HTTPException(status_code=404, detail="Клиент не найден")
    # Нет заготовки — заказ не заводим: иначе клиент дойдёт до оплаты и упрётся в отказ.
    if not await warehouse.has_stock(session, payload.model_name, ct.plate_type):
        raise warehouse.out_of_stock_error(payload.model_name)

    order = Order(
        client_id=client.id,
        case_type_id=ct.id,
        branch=payload.branch,
        model_name=payload.model_name,
        # Черновик: в CRM заказ попадёт только после «Подтвердить» в боте (order_drafts).
        status=OrderStatus.MODEL_SELECTED,
        cost=ct.cost,
        margin=ct.margin,
        total_discount=client.total_discount,
    )
    session.add(order)
    await session.flush()
    await _record_status(session, order, OrderStatus.MODEL_SELECTED, "Выбор из мини-приложения")
    await session.commit()
    await session.refresh(order)
    return await _to_out(session, order)


@router.post("/{order_id}/client-file")
async def add_client_file(
    order_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    file: Annotated[UploadFile, File()],
) -> dict:
    """Файл клиента (материалы для дизайнера). Вызывает бот, скачав файл из мессенджера.

    Атомарно сохраняем в `/media/orders/{id}/…`, регистрируем в media_assets (SHA-256)
    и архивируем на Яндекс.Диск. В materials_files кладём объект с url/disk_url/sha256
    (строки-URL из старых заказов по-прежнему читаются админкой).
    """
    order = await session.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    content = await file.read()
    filename = (file.filename or "file").replace("/", "_")

    ext = media.ext_for(file.content_type, filename, allow_docs=True, data=content)
    if ext is None:
        raise HTTPException(
            status_code=415, detail="Поддерживаются фото (JPG/PNG/WEBP/HEIC) и PDF."
        )
    if len(content) > media.MAX_BYTES:
        raise HTTPException(status_code=413, detail="Файл больше 12 МБ.")
    if not content:
        raise HTTPException(status_code=400, detail="Пустой файл.")

    root = await media_assets.disk_root(session)
    remote = yandex_disk.client_path(root, order_id, filename)
    saved, asset, disk_url = await media_assets.persist(
        session,
        content,
        ext=ext,
        subdir=f"orders/{order_id}",
        kind="image" if ext != "pdf" else "file",
        owner_type="order_material",
        owner_id=order_id,
        original_filename=filename,
        disk_remote_path=remote,
        require_disk=False,
    )
    ref = media_assets.file_ref(
        saved.url,
        disk_url=disk_url,
        sha256=saved.sha256,
        asset_id=asset.id,
    )
    files = [*(order.materials_files or []), ref]
    order.materials_files = files
    await session.commit()
    return {"url": saved.url, "materials_files": files, "sha256": saved.sha256}


@router.post("/{order_id}/mockup-response", response_model=OrderOut)
async def mockup_response(
    order_id: int,
    payload: MockupResponseIn,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrderOut:
    """Ответ клиента на макет из бота: «Подтвердить» → согласование, иначе пересогласование."""
    order = await session.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    if payload.approved:
        await _record_status(session, order, OrderStatus.MOCKUP_APPROVAL, "Клиент подтвердил макет")
    else:
        await _record_status(
            session, order, OrderStatus.MOCKUP_REVISION, "Клиент отправил макет на доработку"
        )
    await session.commit()
    await session.refresh(order)
    return await _to_out(session, order)


@router.post("/{order_id}/confirm", response_model=OrderOut)
async def confirm_order(
    order_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrderOut:
    """Клиент нажал «Подтвердить»: черновик становится заказом и появляется в CRM.

    Идемпотентно: повторное нажатие или уже продвинутый заказ статус не меняют.
    Отменённый черновик подтвердить нельзя — клиент выбирает чехол заново.
    """
    order = await session.get(Order, order_id)
    if order is None or order.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    if order.status in (OrderStatus.CANCELLED, OrderStatus.DRAFT_CANCELLED):
        raise HTTPException(
            status_code=409, detail="Заказ отменён — выберите чехол в каталоге заново."
        )
    if is_draft(order.status):
        await _record_status(
            session, order, OrderStatus.CASE_CONFIRMED, "Клиент нажал «Подтвердить»"
        )
        await session.commit()
        await session.refresh(order)
    return await _to_out(session, order)


class DraftCancelOut(BaseModel):
    cancelled: bool


@router.post("/{order_id}/cancel-draft", response_model=DraftCancelOut)
async def cancel_draft(
    order_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DraftCancelOut:
    """Клиент нажал «Назад» до подтверждения: черновик отменяется и в CRM не попадёт.

    Подтверждённый заказ этим путём не отменить — его ведёт менеджер.
    """
    order = await session.get(Order, order_id)
    if order is None or order.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    if not is_draft(order.status):
        return DraftCancelOut(cancelled=False)
    await _record_status(session, order, OrderStatus.DRAFT_CANCELLED, "Клиент нажал «Назад»")
    await session.commit()
    return DraftCancelOut(cancelled=True)


# Макет ждёт ответа клиента — только в этих статусах есть смысл прислать его снова.
_MOCKUP_AWAITS_ANSWER = (OrderStatus.MOCKUP_SENT,)
_MOCKUP_RESEND_TEXT = "Ваш макет ✨\nПодтвердите его — или отправьте на доработку."


class MockupResendOut(BaseModel):
    queued: bool


@router.post("/{order_id}/resend-mockup", response_model=MockupResendOut)
async def resend_mockup(
    order_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> MockupResendOut:
    """Повторно отправить клиенту макет с кнопками «Подтвердить / Переделать».

    Нужен, когда клиент удалил чат и потерял сообщение с макетом. Кладём в outbox то же
    сообщение kind=mockup, что и при загрузке макета: TG и MAX доставляют его одинаково.
    Статус не меняем.
    """
    order = await session.get(Order, order_id)
    if order is None or order.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    if order.status not in _MOCKUP_AWAITS_ANSWER or not order.mockup_url:
        return MockupResendOut(queued=False)
    client = await session.get(Client, order.client_id)
    if client is None:
        return MockupResendOut(queued=False)
    msg = await session.scalar(select(BotMessage).where(BotMessage.code == "msg_009аб"))
    session.add(
        OutboundMessage(
            client_id=client.id,
            channel=client.channel,
            channel_user_id=client.channel_user_id,
            order_id=order.id,
            kind="mockup",
            text=(msg.text if msg else _MOCKUP_RESEND_TEXT),
            attachment_url=order.mockup_url,
        )
    )
    await session.commit()
    return MockupResendOut(queued=True)


@router.patch("/{order_id}", response_model=OrderOut)
async def update_order(
    order_id: int,
    payload: OrderUpdateIn,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrderOut:
    order = await session.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    if payload.custom_text is not None:
        # Стандарт: имя/буква → выставляем предоплату.
        order.custom_text = payload.custom_text
        await _record_status(session, order, OrderStatus.PREPAYMENT_ISSUED, "Получены имя/буква")
    if payload.materials_text is not None or payload.materials_files is not None:
        # Кастом: материалы получены → выставляем предоплату.
        if payload.materials_text is not None:
            order.materials_text = payload.materials_text
        if payload.materials_files is not None:
            order.materials_files = payload.materials_files
        await _record_status(session, order, OrderStatus.MATERIALS_SUBMITTED, "Получены материалы")
        await _record_status(
            session, order, OrderStatus.PREPAYMENT_ISSUED, "Бот выставил ссылку предоплаты"
        )
        arm_payment_timer(order, restart=True)

    if payload.custom_text is not None:
        arm_payment_timer(order, restart=True)

    await session.commit()
    await session.refresh(order)
    return await _to_out(session, order)
