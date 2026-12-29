"""Pola dodatkowe: definicje w ustawieniach i wartości w zamówieniu."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import connection, transaction

from core.errors import FormError
from core.names import clean_name, save_unique
from core.ordering import apply_order, next_position

from ..models import CustomField


def create_custom_field(account, *, name, kind, options):
    field = CustomField(
        account=account,
        name=clean_name(name),
        kind=kind,
        options=_field_options(kind, options),
        position=next_position(CustomField.objects.filter(account=account)),
    )
    if kind == "select" and not field.options:
        raise FormError({"options": ["Podaj co najmniej jedną wartość listy"]})
    return save_unique(field)


def update_custom_field(field, **changes):
    """Zmienia tylko podane pola: `name`, `options`.
    Typu nie zmieniamy - zapisane wartości mogłyby przestać mu odpowiadać."""
    if "name" in changes:
        field.name = clean_name(changes["name"])
    if "options" in changes:
        field.options = _field_options(field.kind, changes["options"])
    if field.kind == "select" and not field.options:
        raise FormError({"options": ["Podaj co najmniej jedną wartość listy"]})
    return save_unique(field)


@transaction.atomic
def reorder_custom_fields(account, ids):
    apply_order(CustomField.objects.filter(account=account), ids)


@transaction.atomic
def delete_custom_field(field):
    """Usunięte pole znika też z zamówień."""
    key = str(field.id)
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE orders_orders SET custom_fields = custom_fields - %s WHERE account_id = %s AND custom_fields ? %s",
            [key, field.account_id, key],
        )
    field.delete()


def update_custom_fields(order, values):
    """Wartości pól dodatkowych {"<id pola>": wartość} - tylko pola konta, puste usuwają wartość.
    Błędy: FormError({"values.<id pola>": ["Podaj liczbę"]}), wtedy nic się nie zapisuje."""
    values = {str(k): v for k, v in (values or {}).items()}
    result = dict(order.custom_fields)
    errors = {}
    fields = CustomField.objects.filter(account_id=order.account_id, pk__in=[k for k in values if k.isdigit()])
    for field in fields:
        value, error = _cast_value(field, values[str(field.id)])
        if error:
            errors[f"values.{field.id}"] = [error]
        elif value is None:
            result.pop(str(field.id), None)
        else:
            result[str(field.id)] = value
    if errors:
        raise FormError(errors)
    order.custom_fields = result
    order.save(update_fields=["custom_fields"])
    return order


def _cast_value(field, raw):
    """Wartość z formularza w postaci do zapisu: (wartość, None) albo (None, komunikat). Pusta → (None, None)."""
    value = raw.strip() if isinstance(raw, str) else raw
    if value is None or value == "":
        return None, None
    if field.kind == "text":
        return str(value), None
    if field.kind == "number":
        try:
            number = Decimal(re.sub(r"\s", "", str(value)).replace(",", "."))
        except InvalidOperation:
            return None, "Podaj liczbę"
        text = format(number.normalize(), "f")
        return text, None
    if field.kind == "select":
        return (value, None) if value in field.options else (None, "Wybierz wartość z listy")
    if field.kind == "date":
        try:
            return date.fromisoformat(str(value)).isoformat(), None
        except ValueError:
            return None, "Podaj datę"
    if field.kind == "boolean":
        return str(value).lower() not in ("false", "0", "no", "off"), None
    return None, None


def _field_options(kind, options):
    if kind != "select":
        return []
    return list(dict.fromkeys(o.strip() for o in options if o and o.strip()))
