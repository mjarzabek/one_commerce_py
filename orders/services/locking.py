"""Blokada zamówienia na czas zmiany."""

from ..models import Order


def lock(order):
    """Blokada wiersza zamówienia do końca transakcji - odświeża dane z bazy."""
    list(Order.objects.select_for_update().filter(pk=order.pk).values_list("pk", flat=True))
    order.refresh_from_db()
