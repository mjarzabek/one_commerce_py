"""Ustawienia zamówień: statusy, grupy i pola dodatkowe."""

from django.shortcuts import get_object_or_404
from ninja import Router

from core.auth import panel
from core.schemas import MessageOut, message

from .. import selectors, services
from ..models import CustomField, Order, Status, StatusGroup
from ..schemas.settings import (
    FieldIn,
    FieldSettingsOut,
    NameIn,
    ReorderIn,
    ReorderStatusesIn,
    StatusIn,
    StatusSettingsOut,
)

router = Router(
    auth=panel(orders_panel=True, section="orders_settings", setup=services.ensure_setup), tags=["orders: ustawienia"]
)


# --- Ustawienia: statusy i grupy ----------------------------------------------------------------


@router.get("/statuses", response=StatusSettingsOut)
def list_statuses(request):
    return {"tree": selectors.full_status_tree(request.account), "colors": Status.COLORS}


@router.post("/statuses", response=MessageOut)
def create_status(request, payload: StatusIn):
    status = services.create_status(
        request.account, name=payload.name, color=payload.color, status_group_id=payload.status_group_id
    )
    return message(f"Dodano status „{status.name}”.")


@router.patch("/statuses/reorder", response=MessageOut)
def reorder_statuses(request, payload: ReorderStatusesIn):
    services.reorder_statuses(
        request.account, groups=payload.groups, sections=[s.model_dump() for s in payload.sections]
    )
    return message("")


@router.patch("/statuses/{int:status_id}", response=MessageOut)
def update_status(request, status_id: int, payload: StatusIn):
    status = get_object_or_404(Status, account=request.account, pk=status_id)
    services.update_status(status, name=payload.name, color=payload.color, status_group_id=payload.status_group_id)
    return message("Zapisano status.")


@router.patch("/statuses/{int:status_id}/default", response=MessageOut)
def make_default(request, status_id: int):
    status = get_object_or_404(Status, account=request.account, pk=status_id)
    services.make_default(status)
    return message(f"Nowe zamówienia dostaną status „{status.name}”.")


@router.delete("/statuses/{int:status_id}", response=MessageOut)
def delete_status(request, status_id: int):
    status = get_object_or_404(Status, account=request.account, pk=status_id)
    services.delete_status(status)
    return message(f"Usunięto status „{status.name}”.")


@router.post("/groups", response=MessageOut)
def create_group(request, payload: NameIn):
    group = services.create_status_group(request.account, payload.name)
    return message(f"Dodano grupę „{group.name}”.")


@router.patch("/groups/{int:group_id}", response=MessageOut)
def update_group(request, group_id: int, payload: NameIn):
    group = get_object_or_404(StatusGroup, account=request.account, pk=group_id)
    services.rename_status_group(group, payload.name)
    return message("Zapisano grupę.")


@router.delete("/groups/{int:group_id}", response=MessageOut)
def delete_group(request, group_id: int):
    group = get_object_or_404(StatusGroup, account=request.account, pk=group_id)
    group.delete()  # statusy grupy zostają bez grupy (on_delete=SET_NULL)
    return message(f"Usunięto grupę „{group.name}”.")


# --- Ustawienia: pola dodatkowe -----------------------------------------------------------------


@router.get("/fields", response=FieldSettingsOut)
def list_fields(request):
    orders = Order.objects.filter(account=request.account)
    return {
        "fields": [
            {
                "id": f.id,
                "name": f.name,
                "kind": f.kind,
                "options": f.options,
                "orders": orders.filter(custom_fields__has_key=str(f.id)).count(),
            }
            for f in selectors.custom_fields(request.account)
        ],
        "kinds": CustomField.KINDS,
    }


@router.post("/fields", response=MessageOut)
def create_field(request, payload: FieldIn):
    field = services.create_custom_field(
        request.account, name=payload.name, kind=payload.kind or "", options=payload.options.split("\n")
    )
    return message(f"Dodano pole „{field.name}”.")


@router.patch("/fields/reorder", response=MessageOut)
def reorder_fields(request, payload: ReorderIn):
    services.apply_order(CustomField.objects.filter(account=request.account), payload.ids)
    return message("")


@router.patch("/fields/{int:field_id}", response=MessageOut)
def update_field(request, field_id: int, payload: FieldIn):
    field = get_object_or_404(CustomField, account=request.account, pk=field_id)
    services.update_custom_field(field, name=payload.name, options=payload.options.split("\n"))
    return message("Zapisano pole.")


@router.delete("/fields/{int:field_id}", response=MessageOut)
def delete_field(request, field_id: int):
    field = get_object_or_404(CustomField, account=request.account, pk=field_id)
    services.delete_custom_field(field)
    return message(f"Usunięto pole „{field.name}”.")
