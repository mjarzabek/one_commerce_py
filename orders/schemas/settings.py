"""Schematy ustawień zamówień: statusy, grupy i pola dodatkowe."""

from typing import Annotated

from ninja import Field, Schema

from core.schemas import OptionalId, error_message

from ..models import FieldKind, StatusColor
from .orders import CustomFieldOut

Color = Annotated[StatusColor, error_message("Nieznany kolor")]


class StatusIn(Schema):
    name: str = ""
    color: Color = "gray"
    status_group_id: OptionalId = None


class StatusUpdateIn(Schema):
    """Tylko zmieniane pola; `status_group_id` = null - bez grupy."""

    name: str = Field(None)  # pyright: ignore[reportAssignmentType]
    color: Color = Field(None)  # pyright: ignore[reportAssignmentType]
    status_group_id: OptionalId = None


class SectionIn(Schema):
    status_group_id: int | None = None
    statuses: list[int] = []


class ReorderStatusesIn(Schema):
    groups: list[int] = []
    sections: list[SectionIn] = []


class CustomFieldRowOut(CustomFieldOut):
    orders: int


class FieldSettingsOut(Schema):
    fields: list[CustomFieldRowOut]


class FieldIn(Schema):
    name: str = ""
    kind: Annotated[FieldKind, error_message("Wybierz typ pola")]
    options: str = ""


class FieldUpdateIn(Schema):
    """Tylko zmieniane pola. Typu istniejącego pola nie zmieniamy."""

    name: str = Field(None)  # pyright: ignore[reportAssignmentType]
    options: str = Field(None)  # pyright: ignore[reportAssignmentType]


class ReorderIn(Schema):
    ids: list[int] = []
