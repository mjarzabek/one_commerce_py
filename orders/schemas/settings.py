"""Schematy ustawień zamówień: statusy, grupy i pola dodatkowe."""

from ninja import Schema

from .orders import CustomFieldOut


class StatusIn(Schema):
    name: str = ""
    color: str | None = None
    status_group_id: int | None = None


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
    kind: str | None = None
    options: str = ""


class ReorderIn(Schema):
    ids: list[int] = []
