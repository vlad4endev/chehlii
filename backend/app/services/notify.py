"""Сводка непрочитанных сообщений клиентов для внешнего бота-уведомлялки.

Бот опрашивает эндпоинт с курсором: передаёт `after_id` из прошлого ответа
и получает только новые реплики клиентов. Первый запрос без курсора даёт
текущий курсор и не возвращает старые сообщения — чтобы не завалить чат.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import ConsultSender, ConsultStatus
from app.models import Client
from app.models.consult import ConsultMessage, ConsultThread
from app.services.consult import preview_text

MAX_LIMIT = 50
ADMIN_THREAD_PATH = "/admin/consult?id={thread_id}"


@dataclass(frozen=True, slots=True)
class NewMessage:
    id: int
    thread_id: int
    client_name: str
    channel: str
    preview: str
    created_at: datetime
    admin_path: str


@dataclass(frozen=True, slots=True)
class UnreadSummary:
    unread: int
    waiting: int
    cursor: int
    new_messages: list[NewMessage]


def client_name(client: Client) -> str:
    return (client.nickname or client.phone or f"Клиент #{client.id}").strip()


async def unread_summary(
    session: AsyncSession, *, after_id: int | None, limit: int = MAX_LIMIT
) -> UnreadSummary:
    open_unread = (ConsultThread.status == ConsultStatus.OPEN, ConsultThread.unread_admin > 0)
    unread = int(
        await session.scalar(
            select(func.coalesce(func.sum(ConsultThread.unread_admin), 0)).where(*open_unread)
        )
        or 0
    )
    waiting = int(
        await session.scalar(select(func.count()).select_from(ConsultThread).where(*open_unread))
        or 0
    )
    latest = int(await session.scalar(select(func.coalesce(func.max(ConsultMessage.id), 0))) or 0)
    limit = max(1, min(limit, MAX_LIMIT))
    if after_id is None:
        return UnreadSummary(unread=unread, waiting=waiting, cursor=latest, new_messages=[])

    rows = (
        await session.execute(
            select(ConsultMessage, ConsultThread, Client)
            .join(ConsultThread, ConsultThread.id == ConsultMessage.thread_id)
            .join(Client, Client.id == ConsultThread.client_id)
            .where(
                ConsultMessage.id > after_id,
                ConsultMessage.sender == ConsultSender.CLIENT,
                # Уже прочитанное или отвеченное админом — не дёргаем.
                *open_unread,
            )
            .order_by(ConsultMessage.id)
            .limit(limit)
        )
    ).all()
    messages = [
        NewMessage(
            id=msg.id,
            thread_id=thread.id,
            client_name=client_name(client),
            channel=str(client.channel),
            preview=preview_text(msg.text, msg.media),
            created_at=msg.created_at,
            admin_path=ADMIN_THREAD_PATH.format(thread_id=thread.id),
        )
        for msg, thread, client in rows
    ]
    # Курсор не должен перепрыгнуть сообщения, отрезанные лимитом.
    cursor = messages[-1].id if len(messages) >= limit else max(latest, after_id)
    return UnreadSummary(unread=unread, waiting=waiting, cursor=cursor, new_messages=messages)
