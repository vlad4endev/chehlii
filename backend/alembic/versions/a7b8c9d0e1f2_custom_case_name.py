"""Товар для своего принта называется «Кастомный чехол» (ТЗ v5, стр. 2).

Сид раньше создавал его как «Арт-кастом». Переименовываем только эту исходную строку:
если админ уже дал товару своё название, его не трогаем.

Revision ID: a7b8c9d0e1f2
Revises: e2f3a4b5c6d7
Create Date: 2026-12-20 21:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a7b8c9d0e1f2"
down_revision: Union[str, None] = "e2f3a4b5c6d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_NAME = "Арт-кастом"
NEW_NAME = "Кастомный чехол"


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "UPDATE case_types SET name = :new "
            "WHERE is_custom AND name = :old "
            "AND NOT EXISTS (SELECT 1 FROM case_types WHERE name = :new)"
        ),
        {"old": OLD_NAME, "new": NEW_NAME},
    )


def downgrade() -> None:
    # Намеренно пусто: название редактируется в админке, и после отката схемы
    # нельзя отличить переименованную строку от названной так вручную.
    pass
