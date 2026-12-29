"""Kwoty w API: tekst dziesiętny z kropką („99.90”) w obie strony. W bazie i serwisach - grosze (int).

    class PaymentIn(Schema):
        paid: MoneyIn                                       # "99.90" → 9990

    class OrderOut(Schema):
        total: MoneyOut = Field(validation_alias="total_cents")  # 9990 → "99.90"

Zapis z odstępami i walutą („1 299.90 PLN”) to sprawa frontendu.
"""

import re
from typing import Annotated

from pydantic import BeforeValidator, WithJsonSchema
from pydantic_core import PydanticCustomError

_AMOUNT = re.compile(r"[0-9]+(\.[0-9]{1,2})?")
MAX_CENTS = 2**31 - 1  # kolumny z kwotami to IntegerField
DEFAULT_TAX_RATE = 23


def to_cents(value):
    """Tylko tekst - liczba w JSON-ie (99.9) mogłaby zgubić grosze albo być wzięta za grosze."""
    if not isinstance(value, str) or not _AMOUNT.fullmatch(value):
        raise PydanticCustomError("money", "Podaj kwotę, np. 99.90")
    whole, _, fraction = value.partition(".")
    cents = int(whole[:20]) * 100 + int(fraction.ljust(2, "0"))
    if cents > MAX_CENTS:
        raise PydanticCustomError("money_too_big", "Kwota jest za duża")
    return cents


def to_amount(cents):
    whole, fraction = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{whole}.{fraction:02d}"


MoneyIn = Annotated[
    int,
    BeforeValidator(to_cents),
    WithJsonSchema({"type": "string", "pattern": r"^[0-9]+(\.[0-9]{1,2})?$", "example": "99.90"}),
]
MoneyOut = Annotated[str, BeforeValidator(to_amount), WithJsonSchema({"type": "string", "example": "99.90"})]
