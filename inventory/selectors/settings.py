"""Wiersze ekranów ustawień: katalogi, magazyny, grupy cenowe i kategorie z licznikami.

Kolejność jest podana jawnie, bo zapytanie z agregacją pomija `Meta.ordering`."""

from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce

from ..models import Catalog, PriceGroup, Product, Warehouse
from . import config


def catalog_rows(account):
    return (
        config.catalogs(account)
        .prefetch_related("warehouses", "price_groups")
        .annotate(product_count=Count("products", filter=Q(products__parent__isnull=True)))
        .order_by(*Catalog._meta.ordering)
    )


def warehouse_rows(account):
    return (
        config.warehouses(account)
        .prefetch_related("catalogs")
        .annotate(units=Coalesce(Sum("stock_items__on_hand"), 0))
        .order_by(*Warehouse._meta.ordering)
    )


def price_group_rows(account):
    return (
        config.price_groups(account)
        .prefetch_related("catalogs")
        .annotate(priced=Count("prices"))
        .order_by(*PriceGroup._meta.ordering)
    )


def category_rows(account):
    """Kategorie w kolejności drzewa, ze ścieżką („Odzież › Sukienki”)."""
    products = dict(
        Product.objects.filter(account=account, category__isnull=False)
        .values("category_id")
        .annotate(n=Count("id"))
        .values_list("category_id", "n")
    )
    return [
        {
            "id": c.id,
            "name": c.name,
            "path": path,
            "catalog_id": c.catalog_id,
            "parent_id": c.parent_id,
            "source": c.source,
            "products": products.get(c.id, 0),
        }
        for c, path in config.categories_with_paths(account)
    ]


def category_row(account, category_id):
    return next(row for row in category_rows(account) if row["id"] == category_id)
