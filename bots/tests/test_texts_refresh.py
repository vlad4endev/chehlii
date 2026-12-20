"""Правка текста в CRM доходит до бота без перезапуска (раньше тексты грузились один раз)."""

from __future__ import annotations

import asyncio

from bots.core import texts as texts_mod
from bots.core.texts import Texts

CODE = "msg_005аб"


class FakeBackend:
    def __init__(self, text: str) -> None:
        self.rows = [{"code": CODE, "text": text}]
        self.fail = False

    async def get_messages(self) -> list[dict]:
        if self.fail:
            raise RuntimeError("backend недоступен")
        return self.rows


async def test_edited_text_reaches_bot_without_restart(monkeypatch) -> None:
    fake = FakeBackend("Подтвердите заказ: {type}, {model}, цена {price} ₽.")
    monkeypatch.setattr(texts_mod, "backend", fake)
    t = Texts()
    await t.load()

    task = asyncio.create_task(t.refresh_forever(interval=0.01))
    fake.rows = [{"code": CODE, "text": "Вы заказали {type} на {model}, цена {price}₽. Все верно?"}]
    await asyncio.sleep(0.05)
    task.cancel()

    assert t.get(CODE, type="Классика", model="iPhone 15", price="1 200") == (
        "Вы заказали Классика на iPhone 15, цена 1 200₽. Все верно?"
    )


async def test_backend_outage_keeps_last_texts(monkeypatch) -> None:
    fake = FakeBackend("Текст из CRM")
    monkeypatch.setattr(texts_mod, "backend", fake)
    t = Texts()
    assert await t.load()

    fake.fail = True
    assert not await t.load()
    assert t.get(CODE) == "Текст из CRM", "сбой сети не откатывает к дефолту"


async def test_message_removed_in_crm_falls_back_to_default(monkeypatch) -> None:
    fake = FakeBackend("Текст из CRM")
    monkeypatch.setattr(texts_mod, "backend", fake)
    t = Texts()
    await t.load()

    fake.rows = []
    await t.load()
    assert t.get(CODE) == texts_mod.DEFAULTS[CODE]
