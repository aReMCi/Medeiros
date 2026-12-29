"""Run migrations and provision the first administrator before Railway starts the web service."""
import os

from alembic import command
from alembic.config import Config
from argon2 import extract_parameters
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import User
from app.railway import admin_email


def ensure_admin(db: Session) -> None:
    if db.scalar(select(User.id).where(User.role == "admin").limit(1)) is not None:
        return
    email = os.getenv("INITIAL_ADMIN_EMAIL", "")
    password_hash = os.getenv("INITIAL_ADMIN_PASSWORD_HASH", "")
    if not email or not password_hash:
        raise SystemExit("Falta el primer administrador. Genera las variables con python -m app.railway.")
    try:
        extract_parameters(password_hash)
    except ValueError:
        raise SystemExit("Revisa INITIAL_ADMIN_PASSWORD_HASH. Copia el valor completo generado por app.railway.") from None
    email = admin_email(email)
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise SystemExit("El correo inicial ya está asignado a otro usuario.")
    db.add(User(email=email, full_name="Administrador", password_hash=password_hash, role="admin"))
    db.commit()
    print("Primer administrador creado.")


def main() -> None:
    command.upgrade(Config("alembic.ini"), "head")
    with SessionLocal() as db:
        ensure_admin(db)


if __name__ == "__main__":
    main()
