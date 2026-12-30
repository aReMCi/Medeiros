from calendar import monthrange
from datetime import date, datetime

from email_validator import EmailNotValidError, validate_email

FLUJO = "Flujo TV"
PROVIDERS = {
    "Netflix": "netflix",
    "Disney": "disney",
    "HBO MAX": "hbo",
    FLUJO: "flujo",
    "YouTube": "youtube",
    "Spotify": "spotify",
}


def service_account(provider: str, value: str) -> str:
    value = value.strip()
    if provider == FLUJO:
        if not value or len(value) > 120 or "@" in value:
            raise ValueError("Ingresa el nombre de usuario de Flujo TV.")
        return value
    try:
        return validate_email(value, check_deliverability=False, allow_smtputf8=False).normalized
    except EmailNotValidError:
        raise ValueError(f"Ingresa un correo válido para {provider}.") from None


def subscription_period(start_date: str, months_paid: str) -> tuple[date, int, datetime]:
    """Add all paid months at once, clamping the original day only in the target month."""
    try:
        start = date.fromisoformat(start_date)
        if start.year < 1000 or start.isoformat() != start_date:
            raise ValueError
    except ValueError:
        raise ValueError("Ingresa una fecha de inicio válida.") from None
    if not months_paid.isascii() or not months_paid.isdigit() or int(months_paid) < 1:
        raise ValueError("Ingresa un número entero de meses pagados, como mínimo 1.")
    months = int(months_paid)
    year, month_index = divmod(start.year * 12 + start.month - 1 + months, 12)
    if year > date.max.year:
        raise ValueError("La fecha de vencimiento supera el año 9999.")
    month = month_index + 1
    day = min(start.day, monthrange(year, month)[1])
    return start, months, datetime(year, month, day)
