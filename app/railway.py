"""Generate a block for Railway's variable editor locally, without touching a database."""
import json
import secrets
from getpass import getpass

from email_validator import EmailNotValidError, validate_email

from app.security import hash_password


def admin_email(value: str) -> str:
    try:
        return validate_email(value.strip(), check_deliverability=False, allow_smtputf8=False).normalized.lower()
    except EmailNotValidError:
        raise SystemExit("Revisa el correo del administrador.") from None


def main() -> None:
    email = admin_email(input("Correo del administrador del panel: "))
    password = getpass("Contraseña nueva del administrador del panel (12 a 256 caracteres): ")
    if not 12 <= len(password) <= 256 or not password.strip():
        raise SystemExit("La contraseña debe tener entre 12 y 256 caracteres.")
    if password != getpass("Repite la contraseña: "):
        raise SystemExit("Las contraseñas no coinciden.")

    variables = {
        "DATABASE_URL": "${{MySQL.MYSQL_URL}}",
        "SECRET_KEY": secrets.token_urlsafe(48),
        "ENVIRONMENT": "production",
        "COOKIE_SECURE": "true",
        "INITIAL_ADMIN_EMAIL": email,
        "INITIAL_ADMIN_PASSWORD_HASH": hash_password(password),
    }
    print("\nCopia el bloque completo en Variables → RAW Editor del servicio web de Railway.")
    print("Contiene secretos. No lo subas a GitHub ni lo compartas.\n")
    print(json.dumps(variables, indent=2))


if __name__ == "__main__":
    main()
