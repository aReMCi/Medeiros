"""Keep unused, still valid PINs for active customers. Never revive old credentials."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0007_permanent_pins"
down_revision = "0006_customer_pins"
branch_labels = None
depends_on = None


def upgrade() -> None:
    users = sa.table("users", sa.column("id"), sa.column("role"), sa.column("is_active", sa.Boolean()))
    pins = sa.table(
        "customer_pins", sa.column("customer_id"), sa.column("expires_at", sa.DateTime()),
        sa.column("claimed", sa.Boolean()),
    )
    active = sa.select(users.c.id).where(users.c.role == "customer", users.c.is_active.is_(True))
    op.execute(
        pins.update().where(
            pins.c.customer_id.in_(active),
            pins.c.claimed.is_(False),
            pins.c.expires_at > datetime.now(timezone.utc).replace(tzinfo=None),
        ).values(expires_at=None)
    )


def downgrade() -> None:
    # Revision 0006 already accepts permanent PINs. Their old deadlines cannot be reconstructed.
    pass
