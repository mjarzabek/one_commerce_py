"""Odczyt zamówień: widoczność, lista z filtrami, karta i słowniki. Zapis - services/."""

import math
import re

from django.db.models import Count, F, Func, Prefetch, Q, Value
from django.db.models.functions import Lower

from inventory import selectors as inventory
from inventory import stock

from .models import CustomField, Order, Status, StatusChange, StatusGroup
from .schemas.orders import OrderFilters, OrderListing, OrderPageQuery
from .services.items import price_group_for, suggested_price

SORT_COLUMNS = {
    "placed_at": F("placed_at"),
    "number": F("number"),
    "customer": Lower("customer_name"),
    "total": F("total_cents"),
}


# --- Widoczność ---------------------------------------------------------------------------------


def visible_orders(membership):
    """Zamówienia widoczne dla osoby: tylko w dozwolonych statusach (owner i osoby bez ograniczeń - wszystkie)."""
    orders = Order.objects.filter(account_id=membership.account_id)
    return orders if membership.all_statuses else orders.filter(status_id__in=membership.allowed_status_ids)


def visible_statuses(membership):
    """Statusy, które osoba widzi na liście i może ustawić zamówieniu."""
    statuses = Status.objects.filter(account_id=membership.account_id)
    return statuses if membership.all_statuses else statuses.filter(pk__in=membership.allowed_status_ids)


# --- Lista --------------------------------------------------------------------------------------


def filter_orders(orders, filters: OrderFilters):
    """Kwoty w `filters` są już w groszach (MoneyIn)."""
    if filters.status:
        orders = orders.filter(status_id=filters.status)
    elif filters.group:
        orders = orders.filter(status__status_group_id=filters.group)
    if filters.source:
        orders = orders.filter(source=filters.source)
    if filters.shipping:
        orders = orders.filter(shipping_method=filters.shipping)
    if filters.total_min is not None:
        orders = orders.filter(total_cents__gte=filters.total_min)
    if filters.total_max is not None:
        orders = orders.filter(total_cents__lte=filters.total_max)
    # Nieopłacone za pobraniem to osobna pozycja; opłacone pobranie jest wśród opłaconych.
    if filters.payment == "cod":
        orders = orders.filter(payment_method="cod", payment_status="unpaid")
    elif filters.payment == "unpaid":
        orders = orders.filter(payment_status="unpaid").exclude(payment_method="cod")
    elif filters.payment:
        orders = orders.filter(payment_status=filters.payment)
    return _search(orders, filters.q.strip())


def _search(orders, text):
    if not text:
        return orders
    condition = (
        Q(number__icontains=text)
        | Q(customer_name__icontains=text)
        | Q(customer_email__icontains=text)
        | Q(external_id__icontains=text)
    )
    digits = re.sub(r"\D", "", text)
    if len(digits) >= 3:
        orders = orders.alias(
            phone_digits=Func(F("customer_phone"), Value(r"\D"), Value(""), Value("g"), function="regexp_replace")
        )
        condition |= Q(phone_digits__contains=digits)
    return orders.filter(condition)


def list_orders(membership, listing: OrderListing):
    """Widoczne zamówienia pasujące do filtrów, posortowane."""
    column = SORT_COLUMNS[listing.sort]
    order_by = [column.desc(nulls_last=True), "-id"] if listing.dir == "desc" else [column.asc(nulls_last=True), "id"]
    return filter_orders(visible_orders(membership), listing).order_by(*order_by)


def order_page(membership, query: OrderPageQuery):
    """Strona listy. Strona spoza zakresu → ostatnia."""
    orders = list_orders(membership, query)
    total = orders.count()
    pages = max(1, math.ceil(total / query.per))
    page = min(query.page, pages)
    offset = (page - 1) * query.per
    items = orders.select_related("status").prefetch_related("items")[offset : offset + query.per]
    return {"items": list(items), "total": total, "page": page, "pages": pages, "per": query.per}


def neighbors(membership, listing: OrderListing, order_id):
    """Poprzednie i następne zamówienie na liście. Oba puste, gdy zamówienia nie ma na liście."""
    ids = list(list_orders(membership, listing).values_list("id", flat=True))
    if order_id not in ids:
        return {"previous_id": None, "next_id": None}
    index = ids.index(order_id)
    return {
        "previous_id": ids[index - 1] if index > 0 else None,
        "next_id": ids[index + 1] if index + 1 < len(ids) else None,
    }


# --- Karta --------------------------------------------------------------------------------------


def order_details(membership):
    """Widoczne zamówienia z relacjami, których potrzebuje OrderDetailOut."""
    return (
        visible_orders(membership)
        .select_related("account", "status", "warehouse")
        .prefetch_related(
            "items__product__images",
            "items__product__parent__images",
            Prefetch("status_changes", StatusChange.objects.select_related("user", "from_status_ref", "to_status_ref")),
        )
    )


def item_products(order, text):
    """Produkty, które można dodać do zamówienia."""
    found = inventory.search_sellable(order.account, text, price_group=price_group_for(order))
    available = stock.available(order.account, [p.id for p in found], warehouse_id=order.warehouse_id)
    return [
        {
            "id": p.id,
            "name": p.name,
            "sku": p.sku,
            "price_cents": suggested_price(order, p),
            "currency": order.currency,
            "available": available[p.id],
        }
        for p in found
    ]


# --- Słowniki -----------------------------------------------------------------------------------


def custom_fields(account):
    return CustomField.objects.filter(account=account)


def custom_field_rows(account, fields=None):
    """Pola z liczbą zamówień, które mają ich wartość (ustawienia)."""
    orders = Order.objects.filter(account=account)
    return [
        {
            "id": field.id,
            "name": field.name,
            "kind": field.kind,
            "options": field.options,
            "orders": orders.filter(custom_fields__has_key=str(field.id)).count(),
        }
        for field in (custom_fields(account) if fields is None else fields)
    ]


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


def visible_status_tree(membership):
    """Statusy dostępne dla osoby z liczbą zamówień. Grupy bez dostępnych statusów są pomijane."""
    tree = _status_tree(membership.account_id, visible_statuses(membership), visible_orders(membership))
    return {**tree, "groups": [group for group in tree["groups"] if group["statuses"]]}


def full_status_tree(account):
    """Wszystkie statusy i grupy konta (ustawienia)."""
    return _status_tree(account.id, Status.objects.filter(account=account), Order.objects.filter(account=account))


def status_node(account, status_id):
    tree = full_status_tree(account)
    nodes = [*tree["ungrouped"], *(node for group in tree["groups"] for node in group["statuses"])]
    return next(node for node in nodes if node["id"] == status_id)


def status_group_node(account, group_id):
    return next(group for group in full_status_tree(account)["groups"] if group["id"] == group_id)


def _status_tree(account_id, statuses, orders):
    counts = dict(orders.values("status_id").annotate(n=Count("id")).values_list("status_id", "n"))
    by_group = {}
    for status in statuses:
        node = {
            "id": status.id,
            "name": status.name,
            "color": status.color,
            "default": status.default,
            "status_group_id": status.status_group_id,
            "count": counts.get(status.id, 0),
        }
        by_group.setdefault(status.status_group_id, []).append(node)
    groups = StatusGroup.objects.filter(account_id=account_id)
    return {
        "groups": [{"id": g.id, "name": g.name, "statuses": by_group.get(g.id, [])} for g in groups],
        "ungrouped": by_group.get(None, []),
    }
