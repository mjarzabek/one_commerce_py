"""Operacje na klientach (Rails: app/models/customers.rb)."""

import re

from django.db import IntegrityError, transaction

from .models import Customer, Identity

CONTACT_FIELDS = ("name", "email", "phone", "default_address")


def _clean(attrs):
    attrs = {k: v for k, v in (attrs or {}).items() if k in CONTACT_FIELDS}
    if "email" in attrs:
        attrs["email"] = (attrs["email"] or "").strip().lower() or None
    if "phone" in attrs:
        attrs["phone"] = re.sub(r"[^\d+]", "", attrs["phone"] or "") or None
    if "name" in attrs:
        attrs["name"] = (attrs["name"] or "").strip() or None
    return attrs


def _fill_in(customer, attrs):
    """Uzupełnia tylko puste dane kontaktowe - nie nadpisuje tego, co klient już ma."""
    missing = {k: v for k, v in attrs.items() if v and not getattr(customer, k)}
    if missing:
        for key, value in missing.items():
            setattr(customer, key, value)
        customer.save(update_fields=[*missing, "updated_at"])
    return customer


def find_or_create_by_identity(account, *, channel, external_id, handle=None, attrs=None):
    """Klient po tożsamości w kanale albo nowy klient z tą tożsamością.

    find_or_create_by_identity(account, channel="facebook", external_id="1234", handle="Anna Kowalska",
                               attrs={"name": "Anna Kowalska"})
    """
    attrs = _clean(attrs)
    channel, external_id = str(channel), str(external_id)
    try:
        with transaction.atomic():
            identity = (
                Identity.objects.select_related("customer")
                .filter(account=account, channel=channel, external_id=external_id)
                .first()
            )
            if identity:
                return _fill_in(identity.customer, attrs)
            customer = Customer.objects.create(account=account, **attrs)
            Identity.objects.create(
                account=account, customer=customer, channel=channel, external_id=external_id, handle=handle
            )
            return customer
    except IntegrityError:
        # Równoległe utworzenie tej samej tożsamości - bierzemy rekord, który wygrał.
        return Identity.objects.get(account=account, channel=channel, external_id=external_id).customer


def find_or_create(account, attrs):
    """Klient bez tożsamości w kanale (zamówienie ręczne) - dopasowanie po e-mailu, jeśli jest."""
    attrs = _clean(attrs)
    if not any(attrs.get(k) for k in ("name", "email", "phone")):
        raise ValueError("Klient musi mieć nazwę, e-mail, telefon lub tożsamość w kanale")
    existing = attrs.get("email") and Customer.objects.filter(account=account, email=attrs["email"]).first()
    return _fill_in(existing, attrs) if existing else Customer.objects.create(account=account, **attrs)
