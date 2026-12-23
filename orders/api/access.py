"""Dostęp wspólny dla endpointów listy, karty i pozycji."""

from django.shortcuts import get_object_or_404

from core.auth import panel

from .. import selectors, services

orders_auth = panel(orders_panel=True, section="orders", setup=services.ensure_setup)


def get_order(request, order_id):
    """Zamówienie widoczne dla osoby (404 także dla niedozwolonego statusu), świeże z bazy."""
    return get_object_or_404(selectors.order_details(request.membership), pk=order_id)
