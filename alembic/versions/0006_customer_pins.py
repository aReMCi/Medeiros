"""Add customer PINs without modifying existing users or subscriptions."""
import sqlalchemy as sa
from alembic import op

revision = "0006_customer_pins"
down_revision = "0005_flujo_username"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customer_pins",
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("pin_hash", sa.String(255), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("claimed", sa.Boolean(), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), nullable=False),
        sa.Column("locked_until", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM customer_pins")):
        raise RuntimeError("La tabla contiene PIN de clientes. No se puede borrar sin perder sus accesos.")
    op.drop_table("customer_pins")
