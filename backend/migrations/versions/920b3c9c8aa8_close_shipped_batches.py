"""close shipped batches

Revision ID: 920b3c9c8aa8
Revises: 53db4c45c38b
Create Date: 2026-12-13 15:17:23.665672

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "920b3c9c8aa8"
down_revision: str | Sequence[str] | None = "53db4c45c38b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Close batches whose every active box was already handed over."""
    op.execute(
        """
        UPDATE batch SET is_open = false
        WHERE is_open
          AND EXISTS (
            SELECT 1 FROM parcel JOIN shop_order ON shop_order.id = parcel.order_id
            WHERE shop_order.current_batch_id = batch.id AND parcel.active
          )
          AND NOT EXISTS (
            SELECT 1 FROM parcel JOIN shop_order ON shop_order.id = parcel.order_id
            WHERE shop_order.current_batch_id = batch.id
              AND parcel.active
              AND parcel.handed_over_at IS NULL
          )
        """
    )


def downgrade() -> None:
    """Before this revision no batch was ever closed."""
    op.execute("UPDATE batch SET is_open = true WHERE NOT is_open")
