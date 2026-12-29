"""Use a unique phone number for customers and keep existing administrator emails."""
from alembic import op
import sqlalchemy as sa

revision = "0002_customer_phone"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing customers keep their email for the transition. Numbers must be assigned by an admin.
    with op.batch_alter_table("users") as batch:
        batch.alter_column("email", existing_type=sa.String(255), nullable=True)
        batch.add_column(sa.Column("phone", sa.String(15), nullable=True))
        batch.create_unique_constraint("uq_users_phone", ["phone"])


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM users WHERE email IS NULL OR phone IS NOT NULL")):
        raise RuntimeError("Antes de revertir, respalda los celulares, restaura los correos y retira los números.")
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("uq_users_phone", type_="unique")
        batch.drop_column("phone")
        batch.alter_column("email", existing_type=sa.String(255), nullable=False)
