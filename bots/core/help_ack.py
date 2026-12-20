"""Одноразовая отбивка «данные передали» после «Позвать человека».

Клиент нажал кнопку и написал вопрос — ему нужно увидеть, что сообщение дошло и менеджер
скоро ответит. Но только на первую реплику: дальше это живой диалог, подтверждение на каждое
сообщение было бы шумом. Флаг живёт в данных FSM (aiogram FSMContext и maxapi BaseContext
одинаково умеют get_data/update_data), поэтому /start и state.clear() его снимают.
"""

from __future__ import annotations

from typing import Any

HELP_ACK_KEY = "help_ack_pending"
HELP_ACK_CODE = "msg_help_sent"


async def arm_help_ack(ctx: Any) -> None:
    """Клиент позвал человека: следующая его реплика получит отбивку."""
    await ctx.update_data(**{HELP_ACK_KEY: True})


async def take_help_ack(ctx: Any | None) -> bool:
    """True ровно один раз после arm_help_ack; флаг сразу снимается."""
    if ctx is None or not (await ctx.get_data()).get(HELP_ACK_KEY):
        return False
    await ctx.update_data(**{HELP_ACK_KEY: False})
    return True
