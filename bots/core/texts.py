"""Тексты сообщений бота: подгружаются из backend (редактируются в AdminUI).

Есть безопасные дефолты на случай, если сообщение ещё не заведено. Плейсхолдеры
формата {name} подставляются через .format().
"""

from __future__ import annotations

import asyncio
import logging
import re
import time

from bots.core.backend import backend

# Как часто бот перечитывает тексты из CRM. Раньше они грузились один раз при запуске,
# и правки в админке не доходили до клиентов до перезапуска бота.
REFRESH_SECONDS = 30.0
# Перед ответом клиенту тексты перечитываются, если с прошлой загрузки прошло больше этого.
# Иначе правка в CRM ждала бы фоновый цикл, а на старом процессе бота не доходила вовсе.
FRESH_TTL_SEC = 3.0

DEFAULTS: dict[str, str] = {
    "msg_001": "Привет! Это бот для заказа индивидуальных чехлов.",
    "msg_002": "Поделитесь контактом, чтобы продолжить.",
    "msg_003": "Готово! Выберите раздел в меню.",
    "msg_005аб": "Подтвердите заказ: {type}, {model}, цена {price} ₽.",
    "msg_006а": "Напишите имя или букву для чехла.",
    "msg_006б": "Пришлите фото или файлы для кастом-чехла.",
    "msg_006б_done": "Готово. Теперь опишите пожелание текстом — или нажмите «Без описания».",
    "msg_006б_desc": "Опишите пожелание текстом — или нажмите «Без описания».",
    "msg_006б_summary": "Проверьте кастом-чехол:\nОписание: {desc}\nВложений: {files}",
    "msg_007а": "Чехол принят в работу. Оплатите полную стоимость по кнопке.",
    "msg_007б": "Чехол принят, ожидайте макет. Осталось внести предоплату.",
    "msg_007а_full": "Чехол принят в работу. Оплатите полную стоимость по кнопке.",
    "welcome_back": "С возвращением! Ваша скидка — {discount}%.",
    "msg_001_hint": (
        "Если что-то непонятно — нажмите в меню кнопку «Позвать человека»."
    ),
    "msg_cancel": "Заказ отменён из-за отсутствия оплаты.",
    "msg_help": (
        "Менеджер подключится в ближайшее время — пишите здесь. "
        "Можно текст, фото и голосовые.\n\n"
        "Оформление заказа можно продолжить кнопками выше."
    ),
    "msg_help_sent": "Данные передали — с вами сейчас свяжется менеджер.",
    "msg_help_ack": "Передали ваше сообщение менеджеру — ответим здесь. "
    "Чтобы продолжить оформление, нажмите кнопку выше.",
    "msg_help_close": (
        "Диалог закрыт. Если понадобится помощь, напишите сюда или нажмите «Позвать человека»."
    ),
    "msg_offscript": (
        "Передали ваше сообщение менеджеру — ответим здесь. "
        "Чтобы продолжить оформление, нажмите кнопку выше."
    ),
}


class Texts:
    def __init__(self) -> None:
        self._messages: dict[str, str] = {}
        self._meta: dict[str, dict] = {}
        self._checked_at = 0.0
        self._lock = asyncio.Lock()

    async def load(self) -> bool:
        """Перечитать тексты из backend. При сбое остаются последние загруженные."""
        async with self._lock:
            return await self._load_unlocked()

    async def ensure_fresh(self, ttl: float = FRESH_TTL_SEC) -> None:
        """Подтянуть правку из CRM перед ответом клиенту, не чаще чем раз в ttl секунд."""
        if self._checked_at and time.monotonic() - self._checked_at < ttl:
            return
        async with self._lock:
            if self._checked_at and time.monotonic() - self._checked_at < ttl:
                return
            await self._load_unlocked()

    async def _load_unlocked(self) -> bool:
        self._checked_at = time.monotonic()
        try:
            rows = await backend.get_messages()
        except Exception:  # noqa: BLE001
            # backend недоступен — работаем на последних текстах (или дефолтах)
            return False
        # Подменяем целиком: удалённое в CRM сообщение вернётся к дефолту.
        self._messages = {m["code"]: m["text"] for m in rows}
        self._meta = {m["code"]: m for m in rows}
        return True

    async def refresh_forever(self, interval: float = REFRESH_SECONDS) -> None:
        """Фоновая задача бота: правки текстов в CRM доходят до клиентов без перезапуска."""
        while True:
            await asyncio.sleep(interval)
            if not await self.load():
                logging.getLogger(__name__).warning("Тексты бота: backend недоступен")

    def get(self, code: str, **fmt) -> str:
        template = self._messages.get(code) or DEFAULTS.get(code, "")
        if not fmt:
            return template
        try:
            return template.format(**fmt)
        except (KeyError, IndexError, ValueError):
            # Кривой плейсхолдер в тексте из CRM не должен уйти клиенту как «{price}».
            return _fill_known(template, fmt)

    def meta(self, code: str) -> dict:
        """Полная запись bot_messages (media_format, media_url, file_id…)."""
        return dict(self._meta.get(code) or {})


def _fill_known(template: str, fmt: dict) -> str:
    """Подставить известные поля и убрать оставшиеся «{...}», чтобы клиент их не увидел."""

    def repl(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in fmt:
            return str(fmt[key])
        return ""

    filled = re.sub(r"\{([^{}]+)\}", repl, template)
    filled = re.sub(r"[ \t]{2,}", " ", filled)
    return re.sub(r" +([.,!?])", r"\1", filled)


texts = Texts()
