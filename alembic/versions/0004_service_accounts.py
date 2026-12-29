"""Remove customer passwords and give each subscription its own email address."""
import sqlalchemy as sa
from alembic import op

revision = "0004_service_accounts"
down_revision = "0003_multiple_subscriptions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_context().dialect.name == "sqlite":
        op.execute("PRAGMA secure_delete=ON")
    with op.batch_alter_table("users") as batch:
        batch.alter_column("password_hash", existing_type=sa.String(255), nullable=True)
    op.execute("UPDATE users SET password_hash = NULL WHERE role = 'customer'")
    with op.batch_alter_table("users") as batch:
        batch.create_check_constraint("ck_users_customer_no_password", "role != 'customer' OR password_hash IS NULL")
    op.add_column("subscriptions", sa.Column("account_email", sa.String(255), nullable=True))
    subscriptions = sa.table("subscriptions", sa.column("provider", sa.String(80)), sa.column("account_label", sa.String(120)))
    for old, new in (("HBO", "HBO MAX"), ("Flujo", "Flujo TV")):
        op.execute(subscriptions.update().where(subscriptions.c.provider == old).values(
            provider=new,
            account_label=sa.case((subscriptions.c.account_label == old, new), else_=subscriptions.c.account_label),
        ))


def downgrade() -> None:
    raise RuntimeError("Las contraseñas eliminadas de los clientes no se pueden recuperar al revertir la migración.")
