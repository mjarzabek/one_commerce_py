"""Wspólne schematy i typy pól Ninja."""

from typing import Annotated

from ninja import Schema
from pydantic import BeforeValidator


def _blank_to_none(value):
    return None if value == "" else value


# Puste pole formularza albo parametr adresu ("") znaczy „brak”: `Annotated[int | None, BlankAsNone]`.
BlankAsNone = BeforeValidator(_blank_to_none)

# Id z selecta, gdzie "" znaczy „brak” (np. kategoria bez katalogu).
OptionalId = Annotated[int | None, BlankAsNone]


class MessageOut(Schema):
    """Wynik akcji z komunikatem dla użytkownika (Rails: `redirect_to …, notice: "…"`) - frontend pokazuje toast."""

    message: str


def message(text):
    return {"message": text}
