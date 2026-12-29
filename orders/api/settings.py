"""Ustawienia zamówień: statusy, grupy i pola dodatkowe."""

from django.shortcuts import get_object_or_404
from ninja import Router, Status

from core.schemas import NameIn
from panel.auth import panel

from .. import models, selectors, services
from ..models import CustomField, StatusGroup
from ..schemas.orders import StatusGroupOut, StatusNodeOut, StatusTreeOut
from ..schemas.settings import (
    CustomFieldRowOut,
    FieldIn,
    FieldSettingsOut,
    FieldUpdateIn,
    ReorderIn,
    ReorderStatusesIn,
    StatusIn,
    StatusUpdateIn,
)

router = Router(auth=panel(orders_panel=True, section="orders_settings"), tags=["orders: ustawienia"])


# --- Statusy i grupy ----------------------------------------------------------------------------


def _get_status(request, status_id):
    return get_object_or_404(models.Status, account=request.account, pk=status_id)


def _get_group(request, group_id):
    return get_object_or_404(StatusGroup, account=request.account, pk=group_id)


@router.get("/statuses", response=StatusTreeOut)
def list_statuses(request):
    return selectors.full_status_tree(request.account)


@router.post("/statuses", response=StatusNodeOut)
def create_status(request, payload: StatusIn):
    status = services.create_status(request.account, **payload.dict())
    return selectors.status_node(request.account, status.id)


@router.patch("/statuses/reorder", response=StatusTreeOut)
def reorder_statuses(request, payload: ReorderStatusesIn):
    services.reorder_statuses(request.account, **payload.dict())
    return selectors.full_status_tree(request.account)


@router.patch("/statuses/{int:status_id}", response=StatusNodeOut)
def update_status(request, status_id: int, payload: StatusUpdateIn):
    services.update_status(_get_status(request, status_id), **payload.dict(exclude_unset=True))
    return selectors.status_node(request.account, status_id)


@router.patch("/statuses/{int:status_id}/default", response=StatusNodeOut)
def make_default(request, status_id: int):
    services.make_default(_get_status(request, status_id))
    return selectors.status_node(request.account, status_id)


@router.delete("/statuses/{int:status_id}", response={204: None})
def delete_status(request, status_id: int):
    services.delete_status(_get_status(request, status_id))
    return Status(204, None)


@router.post("/groups", response=StatusGroupOut)
def create_group(request, payload: NameIn):
    group = services.create_status_group(request.account, payload.name)
    return selectors.status_group_node(request.account, group.id)


@router.patch("/groups/{int:group_id}", response=StatusGroupOut)
def update_group(request, group_id: int, payload: NameIn):
    services.rename_status_group(_get_group(request, group_id), payload.name)
    return selectors.status_group_node(request.account, group_id)


@router.delete("/groups/{int:group_id}", response={204: None})
def delete_group(request, group_id: int):
    _get_group(request, group_id).delete()  # statusy grupy zostają bez grupy (on_delete=SET_NULL)
    return Status(204, None)


# --- Pola dodatkowe -----------------------------------------------------------------------------


def _get_field(request, field_id):
    return get_object_or_404(CustomField, account=request.account, pk=field_id)


def _field_row(request, field):
    return selectors.custom_field_rows(request.account, [field])[0]


@router.get("/fields", response=FieldSettingsOut)
def list_fields(request):
    return {"fields": selectors.custom_field_rows(request.account)}


@router.post("/fields", response=CustomFieldRowOut)
def create_field(request, payload: FieldIn):
    field = services.create_custom_field(
        request.account, name=payload.name, kind=payload.kind, options=payload.options.split("\n")
    )
    return _field_row(request, field)


@router.patch("/fields/reorder", response=FieldSettingsOut)
def reorder_fields(request, payload: ReorderIn):
    services.reorder_custom_fields(request.account, payload.ids)
    return {"fields": selectors.custom_field_rows(request.account)}


@router.patch("/fields/{int:field_id}", response=CustomFieldRowOut)
def update_field(request, field_id: int, payload: FieldUpdateIn):
    field = _get_field(request, field_id)
    changes = payload.dict(exclude_unset=True)
    if "options" in changes:
        changes["options"] = changes["options"].split("\n")
    services.update_custom_field(field, **changes)
    return _field_row(request, field)


@router.delete("/fields/{int:field_id}", response={204: None})
def delete_field(request, field_id: int):
    services.delete_custom_field(_get_field(request, field_id))
    return Status(204, None)
