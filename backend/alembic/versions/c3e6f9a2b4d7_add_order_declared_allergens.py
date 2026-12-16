"""Snapshot the customer's declared allergies onto each order so the kitchen can see them.

Revision ID: c3e6f9a2b4d7
Revises: 0a7c4e9b2d16
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "c3e6f9a2b4d7"
down_revision: Union[str, Sequence[str], None] = "0a7c4e9b2d16"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("declared_allergens", postgresql.ARRAY(sa.Text()), nullable=True))
    # Backfill from the session's saved answers where they still exist.
    op.execute(
        """
        UPDATE orders o
        SET declared_allergens = ARRAY(
            SELECT jsonb_array_elements_text(s.preferences -> 'allergens')
        )
        FROM sessions s
        WHERE o.session_id = s.id
          AND o.declared_allergens IS NULL
          AND jsonb_typeof(s.preferences -> 'allergens') = 'array'
        """
    )


def downgrade() -> None:
    op.drop_column("orders", "declared_allergens")
