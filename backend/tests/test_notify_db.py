"""Сводка непрочитанных для бота-уведомлялки: курсор, фильтры, лимит.

Запуск: TEST_DATABASE_URL=postgresql+asyncpg://… pytest tests/test_notify_db.py
(каждый тест идёт в транзакции и откатывается).
"""

import os

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.enums import Channel, ConsultSender, ConsultStatus
from app.models import Client
from app.models.consult import ConsultMessage, ConsultThread
from app.services import consult, notify

DB_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DB_URL, reason="нужна PostgreSQL: TEST_DATABASE_URL")


@pytest.fixture
async def session():
    engine = create_async_engine(DB_URL)
    async with engine.connect() as conn:
        outer = await conn.begin()
        s = AsyncSession(
            bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        # Изолируемся от данных, которые уже лежат в тестовой базе.
        await s.execute(update(ConsultThread).values(status=ConsultStatus.CLOSED))
        yield s
        await s.close()
        await outer.rollback()
    await engine.dispose()


async def _thread(s: AsyncSession, uid: str, nickname: str | None = None) -> ConsultThread:
    client = Client(channel=Channel.MAX, channel_user_id=uid, nickname=nickname)
    s.add(client)
    await s.flush()
    return await consult.get_or_create_thread(s, client.id)


async def _say(s: AsyncSession, t: ConsultThread, sender, text=None, media=None) -> None:
    await consult.add_message(s, thread=t, sender=sender, text=text, media=media)


async def _cursor(s: AsyncSession) -> int:
    return int(await s.scalar(select(func.coalesce(func.max(ConsultMessage.id), 0))))


async def test_first_call_gives_cursor_without_old_messages(session) -> None:
    t = await _thread(session, "n1", "Анна")
    await _say(session, t, ConsultSender.CLIENT, "старое")
    s = await notify.unread_summary(session, after_id=None)
    assert s.unread == 1 and s.waiting == 1
    assert s.new_messages == []
    assert s.cursor == await _cursor(session)


async def test_returns_only_new_client_messages(session) -> None:
    t = await _thread(session, "n2", "Анна")
    await _say(session, t, ConsultSender.CLIENT, "старое")
    start = await _cursor(session)
    await _say(session, t, ConsultSender.CLIENT, media=[{"url": "/m/1.jpg", "type": "image"}])
    s = await notify.unread_summary(session, after_id=start)
    assert [m.preview for m in s.new_messages] == ["Фото"]
    m = s.new_messages[0]
    assert m.client_name == "Анна" and m.channel == "max"
    assert m.admin_path == f"/admin/consult?id={t.id}"
    assert s.cursor == m.id
    # Повторный опрос с новым курсором — пусто.
    again = await notify.unread_summary(session, after_id=s.cursor)
    assert again.new_messages == []


async def test_answered_thread_is_not_notified(session) -> None:
    t = await _thread(session, "n3")
    start = await _cursor(session)
    await _say(session, t, ConsultSender.CLIENT, "вопрос")
    await _say(session, t, ConsultSender.ADMIN, "ответ")
    s = await notify.unread_summary(session, after_id=start)
    assert s.new_messages == [] and s.unread == 0
    # Курсор всё равно продвинулся — эти сообщения больше не всплывут.
    assert s.cursor == await _cursor(session)


async def test_limit_does_not_skip_messages(session) -> None:
    t = await _thread(session, "n4")
    start = await _cursor(session)
    for i in range(3):
        await _say(session, t, ConsultSender.CLIENT, f"m{i}")
    first = await notify.unread_summary(session, after_id=start, limit=2)
    assert [m.preview for m in first.new_messages] == ["m0", "m1"]
    rest = await notify.unread_summary(session, after_id=first.cursor, limit=2)
    assert [m.preview for m in rest.new_messages] == ["m2"]
