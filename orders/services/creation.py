"""Tworzenie zamówień - jedyne miejsce, w którym powstają.

create_from(account, source="live", external_id="cart-42",
            customer={"channel": "facebook", "external_id": "1234", "name": "Anna Kowalska"},
            items=[{"product_id": 7, "quantity": 2}],
            shipping={"method": "InPost Paczkomat", "price_cents": 1499})
"""

from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from core.money import DEFAULT_TAX_RATE
from customers import services as customers
from inventory import products as inventory_products
from inventory import services as inventory
from inventory import stock

from ..models import Item, Order, Status, StatusChange
from .addresses import clean_address

# Które ustawienie rezerwacji z Inventory (live / ecommerce / manual) obowiązuje dane źródło zamówienia.
RESERVATION_SOURCE = {"live": "live", "multichannel": "ecommerce", "manual": "manual", "api": "manual"}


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
    status = Status.objects.get(account=account, default=True)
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
                pickup_point=clean_address("pickup", pickup_point),
                billing_address=clean_address("billing", billing_address),
                shipping_address=clean_address(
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
                tax_rate=data.get("tax_rate", DEFAULT_TAX_RATE),
            )
        built.append(item)
    return built
