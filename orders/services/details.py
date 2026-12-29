"""Dane na karcie zamówienia: płatność, dostawa, adresy, klient, notatka."""

import re

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction

from core.errors import ActionError, FormError

from ..models import Order
from .addresses import ADDRESS_COLUMNS, ADDRESS_FIELDS, clean_address
from .locking import lock

PAYMENT_METHOD_LABELS = dict(Order.PaymentMethod.choices)


@transaction.atomic
def update_payment(order, *, paid_cents, payment_method):
    """Kwota wpłacona (grosze, >= 0) i metoda płatności. Status płatności przelicza się sam."""
    if not isinstance(paid_cents, int) or paid_cents < 0:
        raise FormError({"paid": ["Podaj kwotę, np. 99.90"]})
    if payment_method and payment_method not in PAYMENT_METHOD_LABELS:
        raise FormError({"payment_method": ["Nieznana metoda płatności"]})
    lock(order)
    order.paid_cents = paid_cents
    order.payment_method = payment_method or None
    order.save(update_fields=["paid_cents", "payment_method"])
    return order


@transaction.atomic
def update_shipping(order, *, method, price_cents):
    """Sposób i koszt dostawy (grosze, >= 0). Wartość zamówienia i status płatności przeliczają się."""
    if not isinstance(price_cents, int) or price_cents < 0:
        raise FormError({"price": ["Podaj kwotę, np. 14.99"]})
    lock(order)
    order.shipping_method = (method or "").strip() or None
    order.shipping_cents = price_cents
    order.recalculate_totals()
    order.save(update_fields=["shipping_method", "shipping_cents", "subtotal_cents", "total_cents"])
    return order


def update_address(order, kind, attrs, *, wants_invoice=None):
    """Adres: kind = shipping | billing | pickup. Puste pola są pomijane; NIP - same cyfry (10 dla Polski)."""
    if kind not in ADDRESS_FIELDS:
        raise ActionError("Nieznany rodzaj adresu.")
    address = clean_address(kind, attrs)
    if "nip" in address:
        address["nip"] = re.sub(r"[^0-9A-Za-z]", "", address["nip"]).upper()
        country = address.get("country", "")
        polish = not country or country.upper() == "PL" or country.lower() == "polska"
        if polish and not re.fullmatch(r"\d{10}", address["nip"]):
            raise FormError({"nip": ["NIP musi mieć 10 cyfr"]})
    setattr(order, ADDRESS_COLUMNS[kind], address)
    fields = [ADDRESS_COLUMNS[kind]]
    if wants_invoice is not None:
        order.wants_invoice = wants_invoice
        fields.append("wants_invoice")
    order.save(update_fields=fields)
    return order


def update_customer(order, **changes):
    """Dane kontaktowe klienta w zamówieniu (migawka - karta klienta się nie zmienia).
    Zmienia tylko podane pola: `name`, `email`, `phone`; puste czyści pole."""
    changes = {key: (value or "").strip() or None for key, value in changes.items()}
    email = changes.get("email")
    if email:
        try:
            validate_email(email)
        except ValidationError as error:
            raise FormError({"email": ["Nieprawidłowy adres e-mail"]}) from error
    for key, value in changes.items():
        setattr(order, f"customer_{key}", value)
    order.save(update_fields=[f"customer_{key}" for key in changes])
    return order


def update_notes(order, notes):
    order.notes = (notes or "").strip() or None
    order.save(update_fields=["notes"])
    return order
