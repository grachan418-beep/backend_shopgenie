import re
import unicodedata
from pathlib import Path

from django.core.exceptions import ValidationError


_DISPOSABLE_DOMAINS_PATH = Path(__file__).with_name("disposable_email_domains.txt")


def validate_person_or_shop_name(value):
    value = unicodedata.normalize("NFC", value.strip())
    if not 2 <= len(value) <= 60:
        raise ValidationError("Use 2 to 60 characters.")

    for character in value:
        category = unicodedata.category(character)
        if category[0] not in {"L", "M", "N"} and character not in " .-&'":
            raise ValidationError("Use letters, numbers, spaces, and only . - & ' as symbols.")

    compact = "".join(character for character in value if not character.isspace())
    if re.search(r"(.)\1{4,}", compact, flags=re.IGNORECASE):
        raise ValidationError("Repeated-character text is not allowed.")
    return value


def normalize_indian_phone(value):
    compact = re.sub(r"[\s()-]", "", value)
    if compact.startswith("+91"):
        compact = compact[3:]
    elif compact.startswith("91") and len(compact) == 12:
        compact = compact[2:]

    if not re.fullmatch(r"[6-9][0-9]{9}", compact):
        raise ValidationError("Enter a valid 10-digit Indian mobile number.")
    return f"+91{compact}"


def validate_address(value):
    value = unicodedata.normalize("NFC", value.strip())
    if len(value) > 500:
        raise ValidationError("Address must be 500 characters or fewer.")
    if any(unicodedata.category(character).startswith("C") for character in value):
        raise ValidationError("Address contains unsupported characters.")
    if "<" in value or ">" in value:
        raise ValidationError("Address contains unsupported characters.")
    return value


def validate_pincode(value):
    value = value.strip()
    if value and not re.fullmatch(r"[0-9]{6}", value):
        raise ValidationError("Pincode must contain exactly 6 digits.")
    return value


def is_disposable_email(email):
    domain = email.rsplit("@", 1)[-1].lower()
    domains = {
        line.strip().lower()
        for line in _DISPOSABLE_DOMAINS_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    return domain in domains
