import re


def normalize_phone(value: str) -> str | None:
    """Preserve digits, including leading zeros, without assuming a country code."""
    number = value.strip().removeprefix("+")
    digits = re.sub(r"[ ().-]", "", number)
    return digits if re.fullmatch(r"[0-9]{7,15}", digits) else None
