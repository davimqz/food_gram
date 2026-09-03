"""add restaurant like count

Revision ID: 4bf2f15d8a61
Revises: e89b05da3c01
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "4bf2f15d8a61"
down_revision: str | Sequence[str] | None = "e89b05da3c01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "restaurants",
        sa.Column("like_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_check_constraint(
        "ck_restaurant_like_count", "restaurants", "like_count >= 0"
    )
    op.create_index("ix_restaurants_like_count", "restaurants", ["like_count"])


def downgrade() -> None:
    op.drop_index("ix_restaurants_like_count", table_name="restaurants")
    op.drop_constraint("ck_restaurant_like_count", "restaurants", type_="check")
    op.drop_column("restaurants", "like_count")
