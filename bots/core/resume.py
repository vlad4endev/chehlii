"""Возврат клиента к незавершённому заказу (после удаления чата, /start, смены устройства).

Шаг сценария в Redis теряется на /start, а заказ в базе — нет. Поэтому шаг
восстанавливаем по статусу заказа: это единственный надёжный источник правды.
Модуль канал-независимый: TG и MAX только рисуют результат своими кнопками.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from bots.core import delivery

CB_PREFIX = "resume:"  # callback/payload кнопки «Продолжить заказ #N»
MAX_BUTTONS = 5  # больше кнопок в одном сообщении — уже шум


class Step(StrEnum):
    CONFIRM = "confirm"  # показать подтверждение заказа (дальше — материалы или оплата)
    PAY = "pay"  # заново выдать ссылку на оплату
    MOCKUP = "mockup"  # прислать макет с кнопками ещё раз
    DELIVERY = "delivery"  # открыть оформление доставки
    WAIT = "wait"  # действий от клиента не нужно — просто сказать, что происходит
    SHIPPED = "shipped"  # заказ в пути — трек-номер


_DRAFT = {"case_type_selected", "model_selected", "case_confirmed"}
_PREPAY = {"materials_submitted", "prepayment_issued"}
_POSTPAY = {"mockup_approval", "postpayment_issued"}
_IN_DESIGN = {"handed_to_design", "design_in_progress", "mockup_revision"}

_STATUS_RU = {
    "case_type_selected": "ждёт подтверждения",
    "model_selected": "ждёт подтверждения",
    "case_confirmed": "ждёт подтверждения",
    "materials_submitted": "ждёт предоплату",
    "prepayment_issued": "ждёт оплату",
    "prepayment_paid": "оплата получена",
    "handed_to_design": "у дизайнера",
    "design_in_progress": "у дизайнера",
    "mockup_sent": "макет ждёт вашего ответа",
    "mockup_approval": "ждёт оплату остатка",
    "mockup_revision": "дизайнер дорабатывает макет",
    "postpayment_issued": "ждёт оплату остатка",
    **delivery.STATUS_RU,  # одни формулировки с разделом «Доставки»
}


@dataclass(frozen=True)
class Plan:
    step: Step
    text: str
    pay_kind: str | None = None  # для Step.PAY: prepayment / postpayment / delivery


def is_resume_payload(data: str | None) -> bool:
    return bool(data) and str(data).startswith(CB_PREFIX)


def order_id_of(data: str | None) -> int | None:
    if not is_resume_payload(data):
        return None
    try:
        return int(str(data)[len(CB_PREFIX) :])
    except ValueError:
        return None


def status_ru(status: str | None) -> str:
    return _STATUS_RU.get(status or "", "в работе")


def title(order: dict) -> str:
    """«#12 · Кастом · iPhone 15» — коротко, чтобы клиент узнал свой заказ."""
    parts = [f"#{order['id']}"]
    if order.get("case_name"):
        parts.append(str(order["case_name"]))
    if order.get("model_name"):
        parts.append(str(order["model_name"]))
    return " · ".join(parts)


def button_label(order: dict) -> str:
    return f"▶️ Продолжить заказ #{order['id']}"


def list_text(orders: list[dict]) -> str:
    """Текст раздела «Мои заказы»."""
    if not orders:
        return (
            "Сейчас у вас нет заказов в работе.\n"
            "Выберите чехол в каталоге — или нажмите «Позвать человека», "
            "если заказ был, а здесь его нет."
        )
    lines = ["Ваши заказы в работе:\n"]
    lines += [f"{title(o)} — {status_ru(o.get('status'))}" for o in orders]
    lines.append("\nНажмите кнопку заказа, чтобы продолжить с того места, где остановились.")
    return "\n".join(lines)


def start_text(orders: list[dict]) -> str:
    """Подсказка после приветствия на /start, если есть незавершённый заказ."""
    if len(orders) == 1:
        o = orders[0]
        return (
            f"У вас есть заказ {title(o)} — {status_ru(o.get('status'))}.\n"
            "Продолжим с того места, где остановились?"
        )
    return (
        f"У вас {len(orders)} заказа в работе. Выберите, какой продолжить:"
        if 2 <= len(orders) <= 4
        else f"У вас {len(orders)} заказов в работе. Выберите, какой продолжить:"
    )


def plan(order: dict) -> Plan:
    """Куда вернуть клиента по статусу заказа."""
    status = order.get("status") or ""
    prefix = f"Заказ #{order['id']}: "
    if status in _DRAFT:
        return Plan(Step.CONFIRM, "")
    if status in _PREPAY:
        return Plan(Step.PAY, f"{prefix}осталось оплатить — и заказ уйдёт в работу.", "prepayment")
    if status in _POSTPAY:
        return Plan(
            Step.PAY, f"{prefix}макет согласован, осталось оплатить остаток.", "postpayment"
        )
    if status == "mockup_sent":
        if order.get("has_mockup"):
            return Plan(
                Step.MOCKUP, f"{prefix}отправляем макет ещё раз — он придёт следующим сообщением."
            )
        return Plan(Step.WAIT, f"{prefix}макет готов, менеджер пришлёт его в этот чат.")
    if status in delivery.NEEDS_CHECKOUT:
        return Plan(Step.DELIVERY, f"{prefix}{status_ru(status)}.")
    if status == "shipped":
        track = order.get("tracking_code")
        tail = f" Трек-номер: {track}" if track else " Трек-номер пришлём, как только он появится."
        return Plan(Step.SHIPPED, f"{prefix}заказ в пути 🚚{tail}")
    if status in _IN_DESIGN:
        return Plan(
            Step.WAIT, f"{prefix}дизайнер работает над макетом — пришлём его сюда, как будет готов."
        )
    if status == "prepayment_paid":
        return Plan(
            Step.WAIT, f"{prefix}оплата получена, заказ в работе. Следующий шаг пришлём сюда."
        )
    return Plan(
        Step.WAIT, f"{prefix}{status_ru(status)}. Мы напишем, когда понадобится ваше действие."
    )


def find(orders: list[dict], order_id: int) -> dict | None:
    """Заказ из списка клиента. Чужой или завершённый заказ по id не открываем."""
    return next((o for o in orders if int(o.get("id") or 0) == int(order_id)), None)
