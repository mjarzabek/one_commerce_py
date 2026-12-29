"""Kwoty w groszach ↔ tekst (Rails: Inventory.format_price / format_money_input / parse_money)."""

import re
from decimal import Decimal

from core.money import MAX_CENTS

_MONEY = re.compile(r"\d+(\.\d{1,2})?")


def parse_money(value):
    """„199.99”, „1 299” → grosze (wpisany przecinek też przyjmujemy); None dla nieprawidłowej albo za dużej kwoty."""
    normalized = re.sub(r"\s", "", str(value or "")).replace(",", ".")
    if not _MONEY.fullmatch(normalized):
        return None
    cents = int(Decimal(normalized) * 100)
    return cents if cents <= MAX_CENTS else None


def format_money_input(cents):
    """Grosze → wartość pola formularza („199.90”); None bez kwoty."""
    if cents is None:
        return None
    return f"{cents / 100:.2f}"


def format_price(cents, currency="PLN"):
    """„1 299.90 PLN” - zawsze z kodem waluty."""
    return None if cents is None else _format(cents, currency)


def _format(cents, currency):
    whole, fraction = divmod(abs(cents), 100)
    grouped = f"{whole:,}".replace(",", " ")
    sign = "-" if cents < 0 else ""
    return f"{sign}{grouped}.{fraction:02d} {currency}"


def price_range(cents_list, currency):
    """„99.00 PLN - 149.00 PLN” (najniższa i najwyższa) albo jedna cena; None bez cen."""
    values = sorted({c for c in cents_list if c is not None})
    if not values:
        return None
    ends = [values[0]] if values[0] == values[-1] else [values[0], values[-1]]
    return " - ".join(_format(c, currency) for c in ends)
