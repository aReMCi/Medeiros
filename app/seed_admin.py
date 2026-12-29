from getpass import getpass

from sqlalchemy import select

from app.database import SessionLocal
from app.models import User
from app.security import hash_password


def main() -> None:
    email = input("Correo del administrador: ").strip().lower()
    full_name = input("Nombre: ").strip()
    password = getpass("Contraseña (mínimo 6 caracteres): ")
    if len(password) < 6:
        raise SystemExit("La contraseña debe tener al menos 6 caracteres.")
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.email == email)):
            raise SystemExit("Ya existe una cuenta con ese correo.")
        db.add(User(email=email, full_name=full_name, password_hash=hash_password(password), role="admin"))
        db.commit()
    print("Administrador creado.")


if __name__ == "__main__":
    main()
