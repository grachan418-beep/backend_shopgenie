"""Comparison keys for existing shop listings. Keep the listing ID shop-specific."""
import re
from decimal import Decimal


def normalize(value):
    return " ".join(str(value or "").casefold().split())


def barcode_key(value):
    code = normalize(value)
    if len(code) in (8, 12, 13, 14) and code.isascii() and code.isdigit() and int(code):
        if sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(reversed(code))) % 10 == 0:
            return code.zfill(14)
    return code


def size_key(value):
    size = normalize(value)
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*(kg|g|gm|grams?|ml|l|ltr|liters?|litres?|pcs|pieces?|units?|pack)", size)
    if not match:
        return size
    amount, unit = match.groups()
    amount = Decimal(amount)
    if unit in {"kg", "g", "gm", "gram", "grams"}:
        return "g", amount * (1000 if unit == "kg" else 1)
    if unit in {"ml", "l", "ltr", "liter", "liters", "litre", "litres"}:
        return "ml", amount * (1 if unit == "ml" else 1000)
    return "count", amount


def identity(product):
    return (
        normalize(product.name), normalize(product.brand), size_key(product.size),
        normalize(product.unit), barcode_key(product.barcode),
    )
