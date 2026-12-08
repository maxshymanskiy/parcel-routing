"""add shop order drafts

Revision ID: c6bf781d9e02
Revises: 5e89ad9be536
"""

import sqlalchemy as sa
from alembic import op

revision = "c6bf781d9e02"
down_revision = "5e89ad9be536"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shop_order",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("delivery_id", sa.Uuid(), nullable=False),
        sa.Column("initial_pickup_point_id", sa.Uuid(), nullable=False),
        sa.Column("draft_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.Text(), server_default="draft", nullable=False),
        sa.CheckConstraint("state = 'draft'", name="ck_shop_order_state"),
        sa.ForeignKeyConstraint(["initial_pickup_point_id"], ["pickup_point.id"]),
        sa.ForeignKeyConstraint(["shop_id"], ["shop.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("delivery_id", name="uq_shop_order_delivery_id"),
    )


def downgrade() -> None:
    op.drop_table("shop_order")
