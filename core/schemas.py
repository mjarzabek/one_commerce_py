"""Wspólne schematy i typy pól Ninja."""

from typing import Annotated

from ninja import Schema
from pydantic import BeforeValidator, ValidationError, WrapValidator
from pydantic_core import PydanticCustomError


def _blank_to_none(value):
    return None if value == "" else value


# Puste pole formularza albo parametr adresu ("") znaczy „brak”: `Annotated[int | None, BlankAsNone]`.
BlankAsNone = BeforeValidator(_blank_to_none)

# Id z selecta, gdzie "" znaczy „brak” (np. kategoria bez katalogu).
OptionalId = Annotated[int | None, BlankAsNone]


def error_message(text):
    """Własny komunikat zamiast domyślnego (angielskiego) Pydantica:

    Annotated[int, Field(ge=0), error_message("Podaj stan (0 lub więcej)")]
    """

    def validate(value, handler):
        try:
            return handler(value)
        except ValidationError as error:
            raise PydanticCustomError("invalid", text) from error

    return WrapValidator(validate)


class NameIn(Schema):
    name: str = ""
