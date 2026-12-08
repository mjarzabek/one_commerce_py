"""Uprawnienia w panelu (Rails: concerns/accounts/authorization.rb + Pundit, concerns/licensing/requires_module.rb).

Użycie w endpointach Ninja:

    @router.get("/statuses")
    def list_statuses(request):
        require_section(request, "orders_settings")
        ...
"""

from ninja.errors import HttpError

from accounts.models import Membership
from licensing import services as licensing


def require_section(request, key):
    """Rzuca 403, gdy osoba nie ma dostępu do zakładki (Rails: `requires_section :orders`)."""
    if key not in Membership.SECTIONS:
        raise ValueError(f"Nieznana zakładka: {key}")
    membership = getattr(request, "membership", None)
    if membership is None or not membership.has_section(key):
        raise HttpError(403, "Brak dostępu.")


def require_owner(request):
    membership = getattr(request, "membership", None)
    if membership is None or not membership.is_owner:
        raise HttpError(403, "Brak dostępu.")


def require_module(request, mod):
    """Rzuca 402, gdy konto nie ma aktywnego modułu (Rails: `requires_module :live`)."""
    if not licensing.is_enabled(request.account, mod):
        raise HttpError(402, f"Konto nie ma aktywnego modułu {mod}.")


def require_orders_panel(request):
    if not licensing.orders_panel(request.account):
        raise HttpError(402, "Zamówienia są dostępne z modułem Live lub MultiChannel.")
