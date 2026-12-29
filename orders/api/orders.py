"""Lista i karta zamówienia. Akcje na zamówieniu zwracają jego aktualny stan."""

from django.shortcuts import get_object_or_404
from ninja import Query, Router

from core.errors import ActionError

from .. import selectors, services
from ..schemas.orders import (
    AddressIn,
    BulkStatusIn,
    BulkStatusOut,
    CustomerIn,
    CustomFieldOut,
    FieldsIn,
    NeighborsOut,
    NotesIn,
    OrderDetailOut,
    OrderListing,
    OrderPageOut,
    OrderPageQuery,
    PaymentIn,
    ShippingIn,
    StatusChangeIn,
    StatusTreeOut,
)
from .access import get_order, orders_auth

router = Router(auth=orders_auth, tags=["orders"])


# --- Lista i słowniki ---------------------------------------------------------------------------


@router.get("", response=OrderPageOut)
def list_orders(request, query: Query[OrderPageQuery]):
    return selectors.order_page(request.membership, query)


@router.get("/statuses", response=StatusTreeOut)
def list_statuses(request):
    """Statusy dostępne dla osoby, z liczbą zamówień."""
    return selectors.visible_status_tree(request.membership)


@router.get("/shipping-methods", response=list[str])
def list_shipping_methods(request):
    return selectors.shipping_methods(request.account)


@router.get("/custom-fields", response=list[CustomFieldOut])
def list_custom_fields(request):
    return selectors.custom_fields(request.account)


@router.post("/bulk/status", response=BulkStatusOut)
def bulk_change_status(request, payload: BulkStatusIn):
    orders = selectors.visible_orders(request.membership)
    if payload.all:
        orders = selectors.filter_orders(orders, payload.filters).exclude(pk__in=payload.excluded_ids)
    else:
        orders = orders.filter(pk__in=payload.ids)
    if not orders.exists():
        raise ActionError("Nie zaznaczono zamówień.")
    status = selectors.visible_statuses(request.membership).filter(pk=payload.status_id).first()
    if status is None:
        raise ActionError("Nieznany status.")
    return {"updated": services.change_statuses(orders, status, user=request.user)}


# --- Karta --------------------------------------------------------------------------------------


@router.get("/{int:order_id}", response=OrderDetailOut)
def show_order(request, order_id: int):
    return get_order(request, order_id)


@router.get("/{int:order_id}/neighbors", response=NeighborsOut)
def show_neighbors(request, order_id: int, listing: Query[OrderListing]):
    """Poprzednie i następne zamówienie na liście o podanych filtrach i kolejności."""
    return selectors.neighbors(request.membership, listing, order_id)


@router.patch("/{int:order_id}", response=OrderDetailOut)
def update_notes(request, order_id: int, payload: NotesIn):
    services.update_notes(get_order(request, order_id), payload.notes)
    return get_order(request, order_id)


@router.patch("/{int:order_id}/status", response=OrderDetailOut)
def change_status(request, order_id: int, payload: StatusChangeIn):
    order = get_order(request, order_id)
    status = get_object_or_404(selectors.visible_statuses(request.membership), pk=payload.status_id)
    services.change_status(order, status, user=request.user, note=payload.note)
    return get_order(request, order_id)


@router.patch("/{int:order_id}/payment", response=OrderDetailOut)
def update_payment(request, order_id: int, payload: PaymentIn):
    order = get_order(request, order_id)
    method = payload.payment_method if "payment_method" in payload.model_fields_set else order.payment_method
    services.update_payment(order, paid_cents=payload.paid, payment_method=method or None)
    return get_order(request, order_id)


@router.patch("/{int:order_id}/shipping", response=OrderDetailOut)
def update_shipping(request, order_id: int, payload: ShippingIn):
    order = get_order(request, order_id)
    sent = payload.model_fields_set
    services.update_shipping(
        order,
        method=payload.method if "method" in sent else order.shipping_method,
        price_cents=payload.price if "price" in sent else order.shipping_cents,
    )
    return get_order(request, order_id)


@router.patch("/{int:order_id}/address", response=OrderDetailOut)
def update_address(request, order_id: int, payload: AddressIn):
    wants_invoice = payload.wants_invoice if payload.kind == "billing" else None
    order = get_order(request, order_id)
    services.update_address(order, payload.kind, payload.address, wants_invoice=wants_invoice)
    return get_order(request, order_id)


@router.patch("/{int:order_id}/customer", response=OrderDetailOut)
def update_customer(request, order_id: int, payload: CustomerIn):
    services.update_customer(get_order(request, order_id), **payload.dict(exclude_unset=True))
    return get_order(request, order_id)


@router.patch("/{int:order_id}/fields", response=OrderDetailOut)
def update_fields(request, order_id: int, payload: FieldsIn):
    services.update_custom_fields(get_order(request, order_id), payload.values)
    return get_order(request, order_id)
