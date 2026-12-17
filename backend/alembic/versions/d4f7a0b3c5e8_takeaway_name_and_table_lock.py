"""Takeaway customer name, device id for table reuse, and an index for the table lock.

Revision ID: d4f7a0b3c5e8
Revises: c3e6f9a2b4d7
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "d4f7a0b3c5e8"
down_revision: Union[str, Sequence[str], None] = "c3e6f9a2b4d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("customer_name", sa.Text(), nullable=True))
    op.add_column("orders", sa.Column("device_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_index(
        "ix_orders_cafe_table_open",
        "orders",
        ["cafe_id", "table_number"],
        postgresql_where=sa.text("order_type = 'dine_in' AND status IN ('placed', 'preparing', 'ready')"),
    )


def downgrade() -> None:
    op.drop_index("ix_orders_cafe_table_open", table_name="orders")
    op.drop_column("orders", "device_id")
    op.drop_column("orders", "customer_name")
