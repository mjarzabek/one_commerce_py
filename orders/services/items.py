"""Pozycje zamówienia. Każda zmiana przelicza wartość zamówienia, a rezerwacje idą za pozycjami, dopóki zamówienie
ma aktywną rezerwację. Pierwszy produkt z katalogu dodany do zamówienia z włączonymi rezerwacjami też jest rezerwowany.
Gdy towar już zszedł ze stanu, nie można zmieniać ilości ani produktów (ceny i nazwy - tak)."""

from django.db import transaction

from core.errors import ActionError, FormError
from core.money import DEFAULT_TAX_RATE
from inventory import products as inventory_products
from inventory import services as inventory
from inventory import stock
from inventory.models import Warehouse

from ..models import Item
from .locking import lock

ITEM_ERRORS = {
    "quantity": "Podaj liczbę sztuk (co najmniej 1)",
    "unit_price": "Podaj cenę, np. 99.90",
    "name": "Podaj nazwę",
}


def price_group_for(order):
    """Grupa cenowa zamówienia, a gdy ją usunięto - domyślna grupa konta."""
    groups = inventory.price_groups(order.account)
    return groups.filter(pk=order.price_group_id).first() or inventory.default_price_group(order.account)


def suggested_price(order, product):
    """Cena produktu z grupy cenowej (grosze). None, gdy produkt jej nie ma albo jest w innej walucie niż zamówienie
    - wtedy cenę trzeba podać ręcznie."""
    return product.price_cents if product.currency == order.currency else None


def add_item(order, attrs):
    """attrs: {"product_id", "quantity", "unit_price_cents" (opcjonalnie - cena z grupy cenowej zamówienia)}
    albo {"name", "sku", "quantity", "unit_price_cents", "tax_rate"} - pozycja spoza katalogu."""

    def change():
        if attrs.get("product_id"):
            group = price_group_for(order)
            found = inventory_products.find_products(order.account, ids=[int(attrs["product_id"])], price_group=group)
            if not found:
                raise FormError({"product_id": ["Wybierz produkt albo wariant z katalogu"]})
            product = found[0]
            price = attrs["unit_price_cents"] if "unit_price_cents" in attrs else suggested_price(order, product)
            if price is None:
                raise FormError({"unit_price": [ITEM_ERRORS["unit_price"]]})
            item = Item(
                account_id=order.account_id,
                order=order,
                product_id=product.id,
                sku=product.sku,
                name=product.name,
                tax_rate=product.tax_rate,
                quantity=attrs.get("quantity"),
                unit_price_cents=price,
            )
        else:
            item = Item(
                account_id=order.account_id,
                order=order,
                name=(attrs.get("name") or "").strip(),
                sku=(attrs.get("sku") or "").strip() or None,
                quantity=attrs.get("quantity"),
                unit_price_cents=attrs.get("unit_price_cents"),
                tax_rate=attrs["tax_rate"] if attrs.get("tax_rate") is not None else DEFAULT_TAX_RATE,
            )
        _validate_item(item)
        item.save()

    return _change_items(order, touches_stock=bool(attrs.get("product_id")), change=change)


def update_item(order, item_id, attrs):
    """attrs: quantity, unit_price_cents; dla pozycji spoza katalogu także name, sku, tax_rate."""
    item = order.items.get(pk=item_id)
    allowed = (
        ["quantity", "unit_price_cents"]
        if item.product_id
        else ["quantity", "unit_price_cents", "name", "sku", "tax_rate"]
    )
    changes = {k: v for k, v in attrs.items() if k in allowed}
    if "sku" in changes:
        changes["sku"] = (changes["sku"] or "").strip() or None
    if changes.get("tax_rate", 0) is None:
        changes.pop("tax_rate")
    touches_stock = bool(item.product_id) and "quantity" in changes and changes["quantity"] != item.quantity

    def change():
        for key, value in changes.items():
            setattr(item, key, value)
        _validate_item(item)
        item.save()

    return _change_items(order, touches_stock=touches_stock, change=change)


def remove_item(order, item_id):
    item = order.items.get(pk=item_id)
    if order.items.count() <= 1:
        raise ActionError("Zamówienie musi mieć co najmniej jedną pozycję")
    return _change_items(order, touches_stock=bool(item.product_id), change=item.delete)


def _change_items(order, *, touches_stock, change):
    with transaction.atomic():
        lock(order)
        state = stock.stock_state(order)
        if touches_stock and state in ("deducted", "returned"):
            raise FormError({"base": ["Towar zszedł już ze stanu - nie można zmienić ilości ani produktów"]})
        # Zwolnionych rezerwacji (anulowanie) nie odtwarzamy - chyba że zamówienie nie miało już produktów z katalogu.
        reserve = state == "reserved" or (
            order.stock_reserved and not order.items.filter(product__isnull=False).exists()
        )
        change()
        order.recalculate_totals()
        order.save(update_fields=["subtotal_cents", "total_cents"])
        if touches_stock and reserve:
            try:
                _sync_reservations(order)
            except stock.InsufficientStock as error:
                raise FormError(
                    {"quantity": [f"Za mało towaru w magazynie zamówienia (dostępne: {error.available})"]}
                ) from error
            except Warehouse.DoesNotExist as error:
                raise FormError({"product_id": ["Katalog tego produktu nie korzysta z magazynu zamówienia"]}) from error
    return order


def _validate_item(item):
    errors = {}
    if not isinstance(item.quantity, int) or item.quantity <= 0:
        errors["quantity"] = [ITEM_ERRORS["quantity"]]
    if not isinstance(item.unit_price_cents, int) or item.unit_price_cents < 0:
        errors["unit_price"] = [ITEM_ERRORS["unit_price"]]
    if not (item.name or "").strip():
        errors["name"] = [ITEM_ERRORS["name"]]
    if errors:
        raise FormError(errors)


def _sync_reservations(order):
    """Rezerwacje od nowa według bieżących pozycji (w magazynie zamówienia)."""
    stock.release(order)
    totals = {}
    for item in order.items.all():
        if item.product_id:
            totals[item.product_id] = totals.get(item.product_id, 0) + item.quantity
    for product_id, quantity in totals.items():
        stock.reserve(order.account, product_id, quantity, holder=order, warehouse_id=order.warehouse_id)
