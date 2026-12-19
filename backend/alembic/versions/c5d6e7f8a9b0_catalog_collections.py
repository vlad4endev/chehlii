"""Каталог: коллекции готовых дизайнов (ТЗ v5, лента «Коллекции»).

Revision ID: c5d6e7f8a9b0
Revises: b7c8d9e0f1a2
Create Date: 2026-12-19 12:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c5d6e7f8a9b0"
down_revision: Union[str, None] = "b7c8d9e0f1a2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "collections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(64), nullable=False, unique=True),
        sa.Column("cover_url", sa.String(1024), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    # Новая колонка без значения по умолчанию — безопасно для работающей базы.
    op.add_column(
        "case_types",
        sa.Column(
            "collection_id",
            sa.Integer(),
            sa.ForeignKey("collections.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_case_types_collection_id", "case_types", ["collection_id"])


def downgrade() -> None:
    op.drop_index("ix_case_types_collection_id", table_name="case_types")
    op.drop_column("case_types", "collection_id")
    op.drop_table("collections")
