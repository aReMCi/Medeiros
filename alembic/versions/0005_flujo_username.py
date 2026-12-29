"""Store the Flujo TV username separately from email accounts."""
import sqlalchemy as sa
from alembic import op

revision = "0005_flujo_username"
down_revision = "0004_service_accounts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("subscriptions", sa.Column("account_username", sa.String(120), nullable=True))


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM subscriptions WHERE account_username IS NOT NULL")):
        raise RuntimeError("Respalda y retira los usuarios de Flujo TV antes de revertir.")
    with op.batch_alter_table("subscriptions") as batch:
        batch.drop_column("account_username")
