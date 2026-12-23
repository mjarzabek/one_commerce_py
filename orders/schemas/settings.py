"""Schematy ustawień zamówień: statusy, grupy i pola dodatkowe."""

from ninja import Schema

from ..models import StatusColor
from .orders import CustomFieldOut, StatusTreeOut


class StatusSettingsOut(Schema):
    tree: StatusTreeOut
    colors: list[StatusColor]


class StatusIn(Schema):
    name: str = ""
    color: str | None = None
    status_group_id: int | None = None


class NameIn(Schema):
    name: str = ""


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
    kinds: dict[str, str]


class FieldIn(Schema):
    name: str = ""
    kind: str | None = None
    options: str = ""


class ReorderIn(Schema):
    ids: list[int] = []
