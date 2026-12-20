"""Уведомления для внешнего бота: непрочитанные сообщения клиентов.

Авторизация — `Authorization: Bearer <NOTIFY_API_TOKEN>`. Токен отдельный от
внутреннего (X-Internal-Token) и даёт только чтение этой сводки. Без токена в
настройках эндпоинт выключен (fail-closed): он смотрит наружу.
"""

from __future__ import annotations

import secrets
from dataclasses import asdict
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_session
from app.services import notify

router = APIRouter()
Session = Annotated[AsyncSession, Depends(get_session)]


async def require_notify_token(
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    expected = settings.notify_api_token
    if not expected:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Уведомления не настроены")
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(token.strip(), expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Недействительный токен")


class NewMessageOut(BaseModel):
    id: int
    thread_id: int
    client_name: str
    channel: str
    preview: str
    created_at: datetime
    admin_path: str


class UnreadOut(BaseModel):
    unread: int
    waiting: int
    cursor: int
    new_messages: list[NewMessageOut]


@router.get("/unread", dependencies=[Depends(require_notify_token)])
async def unread(
    session: Session,
    after_id: Annotated[int | None, Query(ge=0)] = None,
    limit: Annotated[int, Query(ge=1, le=notify.MAX_LIMIT)] = notify.MAX_LIMIT,
) -> UnreadOut:
    """Сколько непрочитанных и какие реплики клиентов пришли после `after_id`."""
    s = await notify.unread_summary(session, after_id=after_id, limit=limit)
    return UnreadOut(
        unread=s.unread,
        waiting=s.waiting,
        cursor=s.cursor,
        new_messages=[NewMessageOut(**asdict(m)) for m in s.new_messages],
    )
