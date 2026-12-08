"""Operacje na zamówieniach (Rails: app/models/orders.rb + walidacje z app/models/orders/*.rb).

Moduły tworzą i zmieniają zamówienia wyłącznie przez te funkcje:

    create_from(account, source="live", external_id="cart-42",
                customer={"channel": "facebook", "external_id": "1234", "name": "Anna Kowalska"},
                items=[{"product_id": 7, "quantity": 2}],
                shipping={"method": "InPost Paczkomat", "price_cents": 1499})

Błędy dla użytkownika: FormError (422, błędy pól) i ActionError (409, akcja niedozwolona).
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, connection, transaction
from django.db.models import Max
from django.utils import timezone

from core.errors import ActionError, FormError
from customers import services as customers
from inventory import products as inventory_products
from inventory import services as inventory
from inventory import stock

from .models import CustomField, Item, Order, Status, StatusChange, StatusGroup

SOURCE_LABELS = dict(Order.Source.choices)
PAYMENT_STATUS_LABELS = dict(Order.PaymentStatus.choices)
PAYMENT_METHOD_LABELS = dict(Order.PaymentMethod.choices)
STOCK_STATE_LABELS = {
    "deducted": "Ściągnięty",
    "returned": "Zwrócony",
    "reserved": "Rezerwacja",
    "cancelled": "Anulowany",
    "none": "Bez rezerwacji",
}

# Pola adresów zamówienia (JSON): dostawa, dane do faktury i punkt odbioru (paczkomat, punkt kurierski).
ADDRESS_FIELDS = {
    "shipping": ["name", "company", "street", "postal_code", "city", "country", "phone"],
    "billing": ["name", "company", "nip", "street", "postal_code", "city", "country"],
    "pickup": ["name", "code", "street", "postal_code", "city"],
}
ADDRESS_COLUMNS = {"shipping": "shipping_address", "billing": "billing_address", "pickup": "pickup_point"}

# Statusy i grupy, które dostaje każde konto na start (potem edytowalne w ustawieniach). Pierwszy jest domyślny.
DEFAULT_STATUS_GROUPS = ["Do realizacji", "Zakończone"]
DEFAULT_STATUSES = [
    ("Nowe", "blue", "Do realizacji"),
    ("Potwierdzone", "violet", "Do realizacji"),
    ("W realizacji", "amber", "Do realizacji"),
    ("Wysłane", "sky", "Zakończone"),
    ("Dostarczone", "green", "Zakończone"),
    ("Anulowane", "red", None),
    ("Zwrócone", "gray", None),
]

# Które ustawienie rezerwacji z Inventory (live / ecommerce / manual) obowiązuje dane źródło zamówienia.
RESERVATION_SOURCE = {"live": "live", "multichannel": "ecommerce", "manual": "manual", "api": "manual"}

NAME_REQUIRED = "Podaj nazwę"
NAME_TAKEN = "Ta nazwa jest już zajęta"


# --- Konfiguracja konta -------------------------------------------------------------------------


def ensure_setup(account):
    """Domyślne grupy i statusy dla konta bez statusów; konto ze statusami, ale bez domyślnego - pierwszy
    staje się domyślnym. Idempotentne."""
    if Status.objects.filter(account=account, default=True).exists():
        return
    first = Status.objects.filter(account=account).first()
    if first:
        make_default(first)
        return
    try:
        with transaction.atomic():
            groups = {
                name: StatusGroup.objects.create(account=account, name=name, position=i)
                for i, name in enumerate(DEFAULT_STATUS_GROUPS)
            }
            for index, (name, color, group) in enumerate(DEFAULT_STATUSES):
                Status.objects.create(
                    account=account,
                    name=name,
                    color=color,
                    status_group=groups.get(group),
                    position=index,
                    default=index == 0,
                )
    except IntegrityError:
        ensure_setup(account)


def statuses(account):
    ensure_setup(account)
    return Status.objects.filter(account=account)


def status_groups(account):
    ensure_setup(account)
    return StatusGroup.objects.filter(account=account)


def custom_fields(account):
    return CustomField.objects.filter(account=account)


def default_status(account):
    ensure_setup(account)
    return Status.objects.get(account=account, default=True)


def shipping_methods(account):
    """Sposoby dostawy użyte w zamówieniach konta (alfabetycznie) - podpowiedzi w formularzach i filtrze listy."""
    return list(
        Order.objects.filter(account=account)
        .exclude(shipping_method__isnull=True)
        .exclude(shipping_method="")
        .order_by("shipping_method")
        .values_list("shipping_method", flat=True)
        .distinct()
    )


def next_number(account, at=None):
    """Kolejny numer zamówienia w roku: 2026/000001. Licznik zwiększany atomowo w bazie (UPSERT)."""
    year = (at or timezone.now()).year
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO orders_number_sequences (account_id, year, last_value) VALUES (%s, %s, 1) "
            "ON CONFLICT (account_id, year) DO UPDATE SET last_value = orders_number_sequences.last_value + 1 "
            "RETURNING last_value",
            [account.id, year],
        )
        value = cursor.fetchone()[0]
    return f"{year}/{value:06d}"


# --- Widoczność (Rails: Orders::OrderPolicy, Orders::StatusPolicy) ---------------------------------


def visible_orders(membership):
    """Zamówienia widoczne dla osoby: tylko w dozwolonych statusach (owner i osoby bez ograniczeń - wszystkie)."""
    scope = Order.objects.filter(account_id=membership.account_id)
    return scope if membership.all_statuses else scope.filter(status_id__in=membership.allowed_status_ids)


def visible_statuses(membership):
    """Statusy, które osoba widzi na liście i może ustawić zamówieniu."""
    scope = Status.objects.filter(account_id=membership.account_id)
    return scope if membership.all_statuses else scope.filter(pk__in=membership.allowed_status_ids)


# --- Tworzenie zamówienia -----------------------------------------------------------------------


def create_from(
    account,
    *,
    source,
    items,
    external_id=None,
    source_channel=None,
    customer=None,
    price_group=None,
    warehouse_id=None,
    shipping=None,
    billing_address=None,
    shipping_address=None,
    pickup_point=None,
    notes=None,
    placed_at=None,
    user=None,
    payment_method=None,
    payment_status=None,
    paid_cents=None,
    wants_invoice=False,
    customer_message=None,
):
    """Tworzy zamówienie z pozycjami i rezerwuje towar - wszystko albo nic.

    items:    [{"product_id", "quantity", "unit_price_cents" (opcjonalnie - cena z grupy cenowej)}]
              albo pozycja spoza katalogu: [{"sku", "name", "quantity", "unit_price_cents", "tax_rate"}]
    customer: {"channel", "external_id", "handle", "name", "email", "phone"} - z tożsamością w kanale,
              {"name", "email", "phone"} - zamówienie ręczne; None - bez klienta.

    Ceny i waluta z `price_group` (domyślnie: domyślna grupa katalogu zamawianych produktów). Magazyn: `warehouse_id`
    albo magazyn ustawiony dla źródła. Towar jest rezerwowany od razu, jeśli źródło ma włączone rezerwacje (brak
    towaru → stock.InsufficientStock). Ponowne wywołanie z tym samym `external_id` i `source` zwraca istniejące.
    """
    source = str(source)
    external_id = str(external_id) if external_id is not None else None
    if external_id and (
        existing := Order.objects.filter(account=account, source=source, external_id=external_id).first()
    ):
        return existing
    shipping = shipping or {}
    status = default_status(account)
    reservation_source = RESERVATION_SOURCE[source]

    try:
        with transaction.atomic():
            buyer = _resolve_customer(account, customer)
            price_group = price_group or inventory_products.default_price_group_for(
                account, [i.get("product_id") for i in items]
            )
            order = Order(
                account=account,
                source=source,
                source_channel=source_channel,
                external_id=external_id,
                notes=notes,
                status=status,
                customer_message=(customer_message or "").strip() or None,
                payment_method=payment_method,
                price_group=price_group,
                currency=price_group.currency,
                stock_reserved=stock.reservations_enabled(account, reservation_source),
                warehouse_id=warehouse_id or inventory.warehouse_for_source(account, reservation_source),
                number=next_number(account),
                placed_at=placed_at or timezone.now(),
                customer=buyer,
                customer_name=buyer.display_name if buyer else None,
                customer_email=buyer.email if buyer else None,
                customer_phone=buyer.phone if buyer else None,
                shipping_method=shipping.get("method"),
                shipping_cents=int(shipping.get("price_cents") or 0),
                wants_invoice=wants_invoice,
                pickup_point=_clean_address("pickup", pickup_point),
                billing_address=_clean_address("billing", billing_address),
                shipping_address=_clean_address(
                    "shipping", shipping_address or (buyer.default_address if buyer else None)
                ),
            )
            built = _build_items(account, order, items, price_group)
            order.recalculate_totals(built)
            order.paid_cents = (
                paid_cents if paid_cents is not None else (order.total_cents if str(payment_status) == "paid" else 0)
            )
            order.save()
            for item in built:
                item.order = order
                item.save()
            StatusChange.objects.create(
                account=account, order=order, to_status=status.name, to_status_ref=status, user=user
            )
            if order.stock_reserved:
                for item in built:
                    if item.product_id:
                        stock.reserve(
                            account, item.product_id, item.quantity, holder=order, warehouse_id=order.warehouse_id
                        )
            return order
    except IntegrityError:
        if not external_id:
            raise
        return Order.objects.get(account=account, source=source, external_id=external_id)


def _resolve_customer(account, customer):
    if not customer:
        return None
    if customer.get("channel") and customer.get("external_id"):
        return customers.find_or_create_by_identity(
            account,
            channel=customer["channel"],
            external_id=customer["external_id"],
            handle=customer.get("handle"),
            attrs=customer,
        )
    return customers.find_or_create(account, customer)


def _build_items(account, order, items, price_group):
    if not items:
        raise ValueError("Zamówienie musi mieć co najmniej jedną pozycję")
    ids = [i["product_id"] for i in items if i.get("product_id")]
    found = {p.id: p for p in inventory_products.find_products(account, ids=ids, price_group=price_group)}
    built = []
    for data in items:
        if data.get("product_id"):
            product = found.get(int(data["product_id"]))
            if product is None:
                raise ValueError(f"Produkt {data['product_id']} nie istnieje albo ma warianty - wybierz wariant")
            price = data.get("unit_price_cents", product.price_cents)
            if price is None:
                raise ValueError(
                    f"Produkt {product.sku} nie ma ceny w grupie cenowej zamówienia - podaj unit_price_cents"
                )
            item = Item(
                account=account,
                product_id=product.id,
                sku=product.sku,
                name=product.name,
                tax_rate=product.tax_rate,
                quantity=data["quantity"],
                unit_price_cents=price,
            )
        else:
            item = Item(
                account=account,
                sku=data.get("sku") or None,
                name=data["name"],
                quantity=data["quantity"],
                unit_price_cents=data["unit_price_cents"],
                tax_rate=data.get("tax_rate", 23),
            )
        built.append(item)
    return built


# --- Status, płatność, dostawa, adresy, dane klienta, pola dodatkowe ------------------------------


def _lock(order):
    """Blokada wiersza zamówienia do końca transakcji (Rails: `order.with_lock`) - odświeża dane z bazy."""
    list(Order.objects.select_for_update().filter(pk=order.pk).values_list("pk", flat=True))
    order.refresh_from_db()


@transaction.atomic
def change_status(order, status, *, user=None, note=None):
    """Zmienia status (z wpisem w historii). Ten sam status - bez zmian. Status nie rusza magazynu."""
    if status.account_id != order.account_id:
        raise Status.DoesNotExist
    _lock(order)
    if order.status_id == status.id:
        return order
    previous = order.status
    order.status = status
    order.save(update_fields=["status"])
    StatusChange.objects.create(
        account_id=order.account_id,
        order=order,
        from_status=previous.name,
        from_status_ref=previous,
        to_status=status.name,
        to_status_ref=status,
        user=user,
        note=(note or "").strip() or None,
    )
    return order


def change_statuses(orders, status, *, user=None):
    """Zmiana statusów wielu zamówień. Zwraca liczbę zamówień, którym status faktycznie się zmienił."""
    count = 0
    for order in orders.exclude(status=status).select_related("status"):
        change_status(order, status, user=user)
        count += 1
    return count


def update_payment(order, *, paid_cents, payment_method):
    """Kwota wpłacona (grosze, >= 0) i metoda płatności. Status płatności przelicza się sam."""
    if not isinstance(paid_cents, int) or paid_cents < 0:
        raise FormError({"paid": ["Podaj kwotę, np. 99,90"]})
    if payment_method and payment_method not in PAYMENT_METHOD_LABELS:
        raise FormError({"payment_method": ["Nieznana metoda płatności"]})
    order.paid_cents = paid_cents
    order.payment_method = payment_method or None
    order.save(update_fields=["paid_cents", "payment_method"])
    return order


def update_shipping(order, *, method, price_cents):
    """Sposób i koszt dostawy (grosze, >= 0). Wartość zamówienia i status płatności przeliczają się."""
    if not isinstance(price_cents, int) or price_cents < 0:
        raise FormError({"price": ["Podaj kwotę, np. 14,99"]})
    order.shipping_method = (method or "").strip() or None
    order.shipping_cents = price_cents
    order.recalculate_totals()
    order.save(update_fields=["shipping_method", "shipping_cents", "subtotal_cents", "total_cents"])
    return order


def update_address(order, kind, attrs, *, wants_invoice=None):
    """Adres: kind = shipping | billing | pickup. Puste pola są pomijane; NIP - same cyfry (10 dla Polski)."""
    if kind not in ADDRESS_FIELDS:
        raise ActionError("Nieznany rodzaj adresu.")
    address = _clean_address(kind, attrs)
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


def update_customer(order, *, name, email, phone):
    """Dane kontaktowe klienta w zamówieniu (migawka - karta klienta się nie zmienia)."""
    email = (email or "").strip() or None
    if email:
        try:
            validate_email(email)
        except ValidationError as error:
            raise FormError({"email": ["Nieprawidłowy adres e-mail"]}) from error
    order.customer_name = (name or "").strip() or None
    order.customer_email = email
    order.customer_phone = (phone or "").strip() or None
    order.save(update_fields=["customer_name", "customer_email", "customer_phone"])
    return order


def update_notes(order, notes):
    order.notes = (notes or "").strip() or None
    order.save(update_fields=["notes"])
    return order


def update_custom_fields(order, values):
    """Wartości pól dodatkowych {"<id pola>": wartość} - tylko pola konta, puste usuwają wartość.
    Błędy: FormError({"values.<id pola>": ["Podaj liczbę"]}), wtedy nic się nie zapisuje."""
    values = {str(k): v for k, v in (values or {}).items()}
    result = dict(order.custom_fields)
    errors = {}
    fields = CustomField.objects.filter(account_id=order.account_id, pk__in=[k for k in values if k.isdigit()])
    for field in fields:
        value, error = cast_field_value(field, values[str(field.id)])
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


def cast_field_value(field, raw):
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


def _clean_address(kind, attrs):
    """Tylko znane klucze adresu, bez pustych, wartości jako tekst bez spacji na brzegach."""
    attrs = attrs or {}
    result = {}
    for key in ADDRESS_FIELDS[kind]:
        value = str(attrs.get(key) or "").strip()
        if value:
            result[key] = value
    return result


# --- Pozycje zamówienia -------------------------------------------------------------------------
# Dodanie, zmiana i usunięcie przeliczają wartość zamówienia. Rezerwacje idą za pozycjami, dopóki zamówienie ma
# aktywną rezerwację. Gdy towar już zszedł ze stanu, nie można zmieniać ilości ani produktów (ceny i nazwy - tak).

ITEM_ERRORS = {
    "quantity": "Podaj liczbę sztuk (co najmniej 1)",
    "unit_price": "Podaj cenę, np. 99,90",
    "name": "Podaj nazwę",
}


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


def _change_items(order, *, touches_stock, change):
    with transaction.atomic():
        _lock(order)
        state = stock.stock_state(order)
        if touches_stock and state in ("deducted", "returned"):
            raise FormError({"base": ["Towar zszedł już ze stanu - nie można zmienić ilości ani produktów"]})
        change()
        order.recalculate_totals()
        order.save(update_fields=["subtotal_cents", "total_cents"])
        if touches_stock and state == "reserved":
            try:
                _sync_reservations(order)
            except stock.InsufficientStock as error:
                raise FormError(
                    {"quantity": [f"Za mało towaru w magazynie zamówienia (dostępne: {error.available})"]}
                ) from error
    return order


def _sync_reservations(order):
    """Rezerwacje od nowa według bieżących pozycji (w magazynie zamówienia)."""
    stock.release(order)
    totals = {}
    for item in order.items.all():
        if item.product_id:
            totals[item.product_id] = totals.get(item.product_id, 0) + item.quantity
    for product_id, quantity in totals.items():
        stock.reserve(order.account, product_id, quantity, holder=order, warehouse_id=order.warehouse_id)


def add_item(order, attrs):
    """attrs: {"product_id", "quantity", "unit_price_cents" (opcjonalnie - cena z grupy cenowej zamówienia)}
    albo {"name", "sku", "quantity", "unit_price_cents", "tax_rate"} - pozycja spoza katalogu."""

    def change():
        if attrs.get("product_id"):
            group = inventory.price_groups(order.account).filter(
                pk=order.price_group_id
            ).first() or inventory.default_price_group(order.account)
            found = inventory_products.find_products(order.account, ids=[int(attrs["product_id"])], price_group=group)
            if not found:
                raise FormError({"product_id": ["Wybierz produkt albo wariant z katalogu"]})
            product = found[0]
            price = attrs["unit_price_cents"] if "unit_price_cents" in attrs else product.price_cents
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
                tax_rate=attrs["tax_rate"] if attrs.get("tax_rate") is not None else 23,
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


# --- Magazyn (wołane przez automatyzacje) --------------------------------------------------------


@transaction.atomic
def fulfill_stock(order, *, user=None):
    """Wysyłka: realizuje aktywne rezerwacje, a to, czego jeszcze nie zdjęto ze stanu, zdejmuje teraz."""
    _lock(order)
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
    _lock(order)
    stock.release(order)
    stock.restock(order, user=user)
    return order


@transaction.atomic
def restock(order, *, user=None):
    """Zwrot: przyjęcie towaru z powrotem do magazynów, z których wyszedł."""
    _lock(order)
    stock.restock(order, user=user)
    return order


# --- Ustawienia: statusy, grupy, pola dodatkowe --------------------------------------------------


def _name(value):
    name = (value or "").strip()
    if not name:
        raise FormError({"name": [NAME_REQUIRED]})
    return name


def _save_unique(instance):
    try:
        with transaction.atomic():
            instance.save()
    except IntegrityError as error:
        raise FormError({"name": [NAME_TAKEN]}) from error
    return instance


def _next_position(model, account):
    return (model.objects.filter(account=account).aggregate(m=Max("position"))["m"] or -1) + 1


def _group(account, group_id):
    if group_id in (None, ""):
        return None
    group = StatusGroup.objects.filter(account=account, pk=group_id).first()
    if group is None:
        raise FormError({"status_group_id": ["Grupa nie należy do konta"]})
    return group


def create_status(account, *, name, color, status_group_id):
    status = Status(
        account=account,
        name=_name(name),
        color=_color(color),
        status_group=_group(account, status_group_id),
        position=_next_position(Status, account),
    )
    return _save_unique(status)


def update_status(status, *, name, color, status_group_id):
    group = _group(status.account, status_group_id)
    moved = (group.id if group else None) != status.status_group_id
    status.name, status.color, status.status_group = _name(name), _color(color), group
    if moved:  # po przeniesieniu do innej grupy status trafia na jej koniec
        status.position = _next_position(Status, status.account)
    return _save_unique(status)


def _color(value):
    color = value or "gray"
    if color not in Status.COLORS:
        raise FormError({"color": ["Nieznany kolor"]})
    return color


@transaction.atomic
def make_default(status):
    Status.objects.filter(account_id=status.account_id).exclude(pk=status.pk).update(default=False)
    status.default = True
    status.save(update_fields=["default", "updated_at"])


def delete_status(status):
    if status.default:
        raise ActionError("Nie można usunąć statusu domyślnego - najpierw ustaw inny jako domyślny.")
    if status.orders.exists():
        raise ActionError("Nie można usunąć statusu, który mają zamówienia - najpierw przenieś je do innego statusu.")
    status.delete()


def create_status_group(account, name):
    return _save_unique(StatusGroup(account=account, name=_name(name), position=_next_position(StatusGroup, account)))


def rename_status_group(group, name):
    group.name = _name(name)
    return _save_unique(group)


def apply_order(queryset, ids, *, start=0, **attrs):
    """Kolejność po przeciągnięciu: `ids` w nowej kolejności (rekordy spoza `queryset` są pomijane). `attrs` -
    dodatkowe kolumny (np. grupa statusu). Pozycje od `start`; zwraca następną wolną."""
    records = {r.id: r for r in queryset.filter(pk__in=ids or [])}
    position = start
    for record_id in dict.fromkeys(int(i) for i in ids or []):
        record = records.get(record_id)
        if record is None:
            continue
        changes = {"position": position, **attrs}
        if any(getattr(record, k) != v for k, v in changes.items()):
            queryset.filter(pk=record.pk).update(**changes)
        position += 1
    return position


@transaction.atomic
def reorder_statuses(account, *, groups, sections):
    """Kolejność grup (`groups` - id) i statusów w grupach (`sections` - [{status_group_id, statuses: [id]}],
    status_group_id pusty = bez grupy). Status przeciągnięty do innej grupy zmienia grupę."""
    group_scope = StatusGroup.objects.filter(account=account)
    status_scope = Status.objects.filter(account=account)
    apply_order(group_scope, groups)
    position = 0
    for section in sections:
        raw = section.get("status_group_id")
        group_id = None
        if raw not in (None, ""):
            group = group_scope.filter(pk=raw).first()
            if group is None:
                continue
            group_id = group.id
        position = apply_order(status_scope, section.get("statuses"), start=position, status_group_id=group_id)


def _field_options(kind, options):
    if kind != "select":
        return []
    return list(dict.fromkeys(o.strip() for o in options if o and o.strip()))


def create_custom_field(account, *, name, kind, options):
    if kind not in CustomField.KINDS:
        raise FormError({"kind": ["Wybierz typ pola"]})
    field = CustomField(
        account=account,
        name=_name(name),
        kind=kind,
        options=_field_options(kind, options),
        position=_next_position(CustomField, account),
    )
    if kind == "select" and not field.options:
        raise FormError({"options": ["Podaj co najmniej jedną wartość listy"]})
    return _save_unique(field)


def update_custom_field(field, *, name, options):
    """Typu nie zmieniamy - zapisane wartości mogłyby przestać mu odpowiadać."""
    field.name = _name(name)
    field.options = _field_options(field.kind, options)
    if field.kind == "select" and not field.options:
        raise FormError({"options": ["Podaj co najmniej jedną wartość listy"]})
    return _save_unique(field)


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
