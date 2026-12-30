"""Customer authentication for Medeiros only."""
import re
import secrets
from datetime import timedelta
from functools import cache
from hmac import digest

from app.config import settings
from app.models import CustomerPin, User, utcnow
from app.security import hash_password, verify_password

MAX_FAILURES = 5
LOCK_MINUTES = 15


def valid_pin(value: str) -> bool:
    return re.fullmatch(r"[0-9]{6}", value) is not None


def _pin_input(value: str) -> str:
    # Bind short PINs to a server secret in addition to the per-hash Argon2 salt.
    return digest(settings.secret_key.encode(), b"medeiros/customer-pin/v1:" + value.encode(), "sha256").hex()


@cache
def _dummy_hash() -> str:
    return hash_password(secrets.token_urlsafe(32))


def matches_pin(credential: CustomerPin, value: str) -> bool:
    return verify_password(_pin_input(value), credential.pin_hash)


def set_pin(user: User, value: str) -> None:
    if user.role != "customer" or not valid_pin(value):
        raise ValueError("Se requiere un cliente y un PIN de seis dígitos.")
    if user.pin is None:
        user.pin = CustomerPin(version=1)
    else:
        user.pin.version += 1
    user.pin.pin_hash = hash_password(_pin_input(value))
    user.pin.expires_at = None
    user.pin.claimed = False
    user.pin.failed_attempts = 0
    user.pin.locked_until = None


def generate_pin(user: User) -> str:
    while True:
        value = f"{secrets.randbelow(1_000_000):06d}"
        if not user.pin or not matches_pin(user.pin, value):
            set_pin(user, value)
            return value


def check_pin(credential: CustomerPin | None, value: str) -> bool:
    """Check credentials under a row lock. The caller commits failed attempts too."""
    if not valid_pin(value):
        return False
    now = utcnow()
    if not credential or not credential.is_permanent or (credential.locked_until and credential.locked_until > now):
        # Do comparable work even for unknown and blocked accounts.
        verify_password(_pin_input(value), _dummy_hash())
        return False
    if credential.locked_until:
        credential.locked_until = None
        credential.failed_attempts = 0
    if not matches_pin(credential, value):
        credential.failed_attempts += 1
        if credential.failed_attempts >= MAX_FAILURES:
            credential.locked_until = now + timedelta(minutes=LOCK_MINUTES)
        return False
    credential.failed_attempts = 0
    return True
