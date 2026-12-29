"""Prepare the same database for the Railway pre-deploy step and web startup."""
import os

from alembic import command
from alembic.config import Config
from argon2 import extract_parameters
from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from app.database import Base, engine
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


def _migrate_and_seed(connection: Connection) -> None:
    config = Config("alembic.ini")
    config.attributes["connection"] = connection
    # Let Alembic commit the revision before the separate first-admin transaction.
    command.upgrade(config, "head")
    missing = set(Base.metadata.tables) - set(inspect(connection).get_table_names())
    connection.commit()
    if missing:
        raise RuntimeError(
            f"Faltan tablas después de migrar: {', '.join(sorted(missing))}. "
            "Revisa DATABASE_URL y el historial de Alembic antes de reintentar."
        )
    with Session(bind=connection) as db:
        ensure_admin(db)


def prepare_database(database: Engine) -> None:
    with database.connect() as connection:
        # MySQL DDL implicitly commits. Serialize migrations across simultaneous web workers.
        mysql = connection.dialect.name == "mysql"
        if mysql:
            acquired = connection.scalar(text("SELECT GET_LOCK('medeiros_migrations', 60)"))
            if acquired != 1:
                raise RuntimeError("No se pudo obtener el bloqueo de migración de MySQL.")
            connection.commit()
        try:
            _migrate_and_seed(connection)
        finally:
            if mysql:
                connection.execute(text("SELECT RELEASE_LOCK('medeiros_migrations')"))
    print("Base de datos de Medeiros lista.")


def main() -> None:
    prepare_database(engine)


if __name__ == "__main__":
    main()
