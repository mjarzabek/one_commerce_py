"""Towar zamówienia w magazynie: wysyłka, anulowanie, zwrot (wołane przez automatyzacje)."""

from django.db import transaction

from inventory import stock

from .locking import lock


@transaction.atomic
def fulfill_stock(order, *, user=None):
    """Wysyłka: realizuje aktywne rezerwacje, a to, czego jeszcze nie zdjęto ze stanu, zdejmuje teraz."""
    lock(order)
    stock.commit(order, user=user)
    totals = {}
    for item in order.items.all():
        if item.product_id:
            totals[item.product_id] = totals.get(item.product_id, 0) + item.quantity
    for product_id, quantity in totals.items():
        missing = quantity - stock.sold_quantity(order, product_id)
        if missing > 0:
            stock.deduct(order.account, product_id, missing, holder=order, warehouse_id=order.warehouse_id, user=user)
    return order


@transaction.atomic
def release_stock(order, *, user=None):
    """Anulowanie: zwalnia rezerwacje i przyjmuje z powrotem towar, który już wyszedł."""
    lock(order)
    stock.release(order)
    stock.restock(order, user=user)
    return order


@transaction.atomic
def restock(order, *, user=None):
    """Zwrot: przyjęcie towaru z powrotem do magazynów, z których wyszedł."""
    lock(order)
    stock.restock(order, user=user)
    return order
