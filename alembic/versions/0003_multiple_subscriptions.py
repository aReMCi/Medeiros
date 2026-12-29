"""Allow multiple subscriptions and record calendar billing periods."""
from alembic import op
import sqlalchemy as sa

revision = "0003_multiple_subscriptions"
down_revision = "0002_customer_phone"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # MySQL needs an alternative index for the foreign key before dropping the unique index.
    op.create_index("ix_subscriptions_customer_id", "subscriptions", ["customer_id"])
    with op.batch_alter_table("subscriptions") as batch:
        batch.drop_constraint("uq_subscriptions_customer_id", type_="unique")
        batch.add_column(sa.Column("start_date", sa.Date(), nullable=True))
        batch.add_column(sa.Column("months_paid", sa.Integer(), nullable=True))
        batch.alter_column("plan_label", existing_type=sa.String(120), nullable=True)


def downgrade() -> None:
    connection = op.get_bind()
    if connection.scalar(sa.text(
        "SELECT COUNT(*) FROM (SELECT customer_id FROM subscriptions WHERE customer_id IS NOT NULL "
        "GROUP BY customer_id HAVING COUNT(*) > 1) AS repeated"
    )):
        raise RuntimeError("Hay clientes con varias suscripciones. Reasigna las adicionales antes de revertir.")
    if connection.scalar(sa.text(
        "SELECT COUNT(*) FROM subscriptions WHERE start_date IS NOT NULL OR months_paid IS NOT NULL"
    )):
        raise RuntimeError("Respalda y retira los períodos de pago antes de revertir.")
    op.execute("UPDATE subscriptions SET plan_label = 'Suscripción asignada' WHERE plan_label IS NULL")
    with op.batch_alter_table("subscriptions") as batch:
        batch.create_unique_constraint("uq_subscriptions_customer_id", ["customer_id"])
        batch.drop_column("months_paid")
        batch.drop_column("start_date")
        batch.alter_column("plan_label", existing_type=sa.String(120), nullable=False)
    op.drop_index("ix_subscriptions_customer_id", table_name="subscriptions")
