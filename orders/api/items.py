"""Pozycje zamówienia. Każda zmiana zwraca całe zamówienie, bo przelicza jego wartość i rezerwacje."""

from django.shortcuts import get_object_or_404
from ninja import Router

from .. import selectors, services
from ..schemas.orders import ItemCreateIn, ItemUpdateIn, OrderDetailOut, ProductHitOut
from .access import get_order, orders_auth

router = Router(auth=orders_auth, tags=["orders: pozycje"])


@router.get("/{int:order_id}/items/products", response=list[ProductHitOut])
def item_products(request, order_id: int, q: str = ""):
    return selectors.item_products(get_order(request, order_id), q)


@router.post("/{int:order_id}/items", response=OrderDetailOut)
def add_item(request, order_id: int, payload: ItemCreateIn):
    services.add_item(get_order(request, order_id), _item_attrs(payload))
    return get_order(request, order_id)


@router.patch("/{int:order_id}/items/{int:item_id}", response=OrderDetailOut)
def update_item(request, order_id: int, item_id: int, payload: ItemUpdateIn):
    order = get_order(request, order_id)
    get_object_or_404(order.items, pk=item_id)
    services.update_item(order, item_id, _item_attrs(payload))
    return get_order(request, order_id)


@router.delete("/{int:order_id}/items/{int:item_id}", response=OrderDetailOut)
def remove_item(request, order_id: int, item_id: int):
    order = get_order(request, order_id)
    get_object_or_404(order.items, pk=item_id)
    services.remove_item(order, item_id)
    return get_order(request, order_id)


def _item_attrs(payload):
    """Przesłane pola pod nazwami z serwisu. Pusta cena = nie podano."""
    attrs = payload.dict(exclude_unset=True)
    price = attrs.pop("unit_price", None)
    return attrs if price is None else {**attrs, "unit_price_cents": price}
