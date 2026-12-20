"""Напоминания об оплате: этап уже отправленных сообщений.

Заодно убираем выдуманные отзывы старого сида — только точные совпадения
имени и текста без клиента, заказа и фото.

Revision ID: c3d4e5f6a7b8
Revises: a7b8c9d0e1f2
Create Date: 2026-12-21 01:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, None] = "a7b8c9d0e1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SEED_REVIEWS = (
    ("Марина", "Кастом по рисунку — точь-в-точь, печать супер."),
    ("Илья", "Гравировка аккуратная, пришло быстро."),
    ("Sofia", "Дизайнер помог с макетом. Рекомендую."),
    ("Артём", "Взял в подарок с инициалами — супер."),
    ("Ольга", "Немного задержали, но чехол отличный!"),
)


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column(
            "payment_reminder_stage",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    reviews = sa.table(
        "reviews",
        sa.column("author_name", sa.String),
        sa.column("text", sa.Text),
        sa.column("client_id", sa.BigInteger),
        sa.column("order_id", sa.BigInteger),
        sa.column("photo_url", sa.String),
    )
    for author, text in _SEED_REVIEWS:
        op.execute(
            reviews.delete().where(
                reviews.c.author_name == author,
                reviews.c.text == text,
                reviews.c.client_id.is_(None),
                reviews.c.order_id.is_(None),
                reviews.c.photo_url.is_(None),
            )
        )


def downgrade() -> None:
    op.drop_column("orders", "payment_reminder_stage")
