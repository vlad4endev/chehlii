"""Текст бота msg_help_sent — отбивка на первое сообщение после «Позвать человека».

Бот работает и без строки в БД (встроенный дефолт), но тогда текст нельзя поправить
в админке. Полный сид на проде не запускают: он перезаписывает часть отредактированных
текстов. Поэтому строку добавляем здесь — только если её ещё нет.

Revision ID: e2f3a4b5c6d7
Revises: c5d6e7f8a9b0
Create Date: 2026-12-20 12:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e2f3a4b5c6d7"
down_revision: Union[str, None] = "c5d6e7f8a9b0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CODE = "msg_help_sent"
TRIGGER = "Первое сообщение после «Позвать человека»"
TEXT = "Данные передали — с вами сейчас свяжется менеджер."


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO bot_messages "
            "(code, trigger, text, mode, channel_tg, channel_max, scenario_type, media_format) "
            "SELECT CAST(:code AS VARCHAR), CAST(:trigger AS VARCHAR), CAST(:text AS TEXT), "
            "'auto', true, true, 'base', 'text' "
            "WHERE NOT EXISTS (SELECT 1 FROM bot_messages WHERE code = CAST(:code AS VARCHAR))"
        ),
        {"code": CODE, "trigger": TRIGGER, "text": TEXT},
    )


def downgrade() -> None:
    # Текст, отредактированный в админке, при откате не теряем.
    op.get_bind().execute(
        sa.text("DELETE FROM bot_messages WHERE code = :code AND text = :text"),
        {"code": CODE, "text": TEXT},
    )
