"""add exact restaurant rating sum

Revision ID: c4a7b8d2e901
Revises: 9a7c2e1f4b30
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c4a7b8d2e901"
down_revision: str | Sequence[str] | None = "9a7c2e1f4b30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "restaurants",
        sa.Column(
            "rating_sum",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )
    op.execute(
        """
        UPDATE restaurants AS restaurant
        SET rating_sum = COALESCE((
                SELECT SUM(review.rating)
                FROM reviews AS review
                WHERE review.restaurant_id = restaurant.id
            ), 0),
            rating_count = COALESCE((
                SELECT COUNT(*)
                FROM reviews AS review
                WHERE review.restaurant_id = restaurant.id
            ), 0),
            rating_avg = COALESCE((
                SELECT ROUND(AVG(review.rating)::numeric, 2)
                FROM reviews AS review
                WHERE review.restaurant_id = restaurant.id
            ), 0)
        """
    )
    op.create_check_constraint(
        "ck_restaurant_rating_sum_min",
        "restaurants",
        "rating_sum >= rating_count",
    )
    op.create_check_constraint(
        "ck_restaurant_rating_sum_max",
        "restaurants",
        "rating_sum <= rating_count * 5",
    )


def downgrade() -> None:
    op.drop_constraint("ck_restaurant_rating_sum_max", "restaurants", type_="check")
    op.drop_constraint("ck_restaurant_rating_sum_min", "restaurants", type_="check")
    op.drop_column("restaurants", "rating_sum")
